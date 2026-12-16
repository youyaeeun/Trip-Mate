from base64 import b64encode
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import httpx
from PIL import Image
from PIL.TiffImagePlugin import IFDRational
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from app import main
from app.db import Draft, Run, Session, TripMemory, Version
from app.opening_hours import next_open_start, rule_windows
from app.planner import KOREA, compare_day_orders, generate_from_candidates, make_item, validate_day
from app.schemas import Conditions
from app.tools import Place, Route, Tools, sight_admission


def memory_jpeg():
    exif = Image.Exif()
    exif[274] = 6
    exif[34853] = {1: "N", 2: (IFDRational(37), IFDRational(0), IFDRational(0))}
    with BytesIO() as output, Image.new("RGB", (36, 24), "teal") as photo:
        photo.save(output, format="JPEG", exif=exif)
        return output.getvalue()


class TripFlow(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        engine = create_engine(f"sqlite:///{(Path(directory) / 'test.db').as_posix()}")
        old_engine = Session.kw["bind"]
        Session.configure(bind=engine)
        self.addCleanup(Session.configure, bind=old_engine)
        self.addCleanup(engine.dispose)
        self.enterContext(patch.object(main, "engine", engine))
        self.enterContext(patch.dict("os.environ", {
            "KAKAO_REST_API_KEY": "", "ODSAY_API_KEY": "", "TMAP_APP_KEY": "",
            "GEMINI_API_KEY": "", "WEATHER_PROVIDER": "demo",
        }))
        self.client = self.enterContext(TestClient(main.app))
        self.auth = self.register("test@example.com")
        start = datetime.now(KOREA).date() + timedelta(days=1)
        self.start = start.isoformat()
        self.conditions = {
            "start_date": self.start, "end_date": (start + timedelta(days=2)).isoformat(),
            "arrival_time": "10:00", "departure_time": "18:00", "accommodation": "해운대",
            "people": 3, "budget": 100000, "budget_period": "day", "budget_scope": "person",
            "include_lodging": False, "include_intercity": False, "interests": ["food", "cafe", "sight"],
            "movement": "transit", "walk_limit": 45,
        }

    def request(self, method, path, code=200, *, data=None, auth=None):
        response = self.client.request(method, path, headers=self.auth if auth is None else auth, json=data)
        self.assertEqual(response.status_code, code, response.text)
        return response.json() if response.content else None

    def register(self, email):
        response = self.client.post("/auth/register", json={"email": email, "password": "demo-test-password"})
        self.assertEqual(response.status_code, 201, response.text)
        return {"Authorization": "Bearer " + response.json()["token"]}

    def generate(self, changes=None):
        trip = self.request("POST", "/trips", 201, data={**self.conditions, **(changes or {})})
        path = "/trips/" + trip["id"]
        run = self.request("POST", path + "/generation-runs", 202)
        return path, self.request("GET", path + "/runs/" + run["id"])

    def test_parse_generate_compare_confirm_and_restore(self):
        parsed = self.request("POST", "/trip-requirements/parse", data={
            "text": f"친구 2명과 부산으로 {self.start} 2박 3일 여행. 맛집·카페·관광, 하루 10만 원. 많이 걷기 싫어.",
        })
        self.assertEqual(parsed["fields"]["people"], 3)
        self.assertEqual(parsed["fields"]["budget"], 100000)
        self.assertEqual(parsed["fields"]["end_date"], self.conditions["end_date"])
        self.assertNotIn("budget_scope", parsed["fields"])

        path, run = self.generate()
        self.assertEqual(run["stage"], "done", run)
        first = self.request("GET", path + "/versions/1")
        self.assertEqual(first["plan"]["generation_source"], "rules")
        self.assertEqual(len(first["plan"]["days"]), 3)
        self.assertTrue(all(day["walk"] <= 45 and day["total"] <= 300000 for day in first["plan"]["days"]))
        weather = self.request("GET", path + "/weather?day=" + self.start)
        self.assertTrue(weather["rain"])
        change = {"day": self.start, "request": "비가 오니 야외를 실내로 바꿔줘", "starting_place": "해운대"}
        first_draft = self.request("POST", path + "/replan-drafts", 201, data=change)
        second_draft = self.request("POST", path + "/replan-drafts", 201, data=change)
        self.assertEqual(self.request("GET", path)["current_version"], 1)
        self.assertEqual(first_draft["before"], first["plan"])
        self.assertEqual(first_draft["after"]["days"][1:], first["plan"]["days"][1:])
        self.assertTrue(all(i["place"]["indoor"] for i in first_draft["after"]["days"][0]["items"]))

        confirm = path + "/replan-drafts/" + first_draft["id"] + "/confirm"
        second = self.request("POST", confirm)
        self.assertEqual(second["number"], 2)
        self.assertEqual(self.request("POST", confirm), second)
        self.request("POST", path + "/replan-drafts/" + second_draft["id"] + "/confirm", 409)
        restored = self.request("POST", path + "/versions/1/restore")
        self.assertEqual(restored["number"], 3)
        self.assertEqual(restored["plan"], first["plan"])

    def test_owner_only_and_budget_failure(self):
        path, run = self.generate({"budget": 1})
        self.assertEqual(run["stage"], "failed")
        self.assertIn("예산", run["error"])
        self.assertEqual(self.request("GET", path + "/versions"), [])
        self.request("GET", path, 401, auth={})
        self.request("GET", path, 404, auth=self.register("other@example.com"))

    def test_delete_trip_removes_owned_record_and_history(self):
        path, run = self.generate()
        self.assertEqual(run["stage"], "done")
        trip_id = path.rsplit("/", 1)[1]
        other = self.register("other-owner@example.com")
        preserved = self.request("POST", "/trips", 201, data=self.conditions, auth=other)
        draft = self.request("POST", path + "/replan-drafts", 201, data={
            "day": self.start, "request": "비가 오니 야외를 실내로 바꿔줘", "starting_place": "해운대",
        })
        self.request("DELETE", path, 401, auth={})
        self.request("DELETE", path, 404, auth=other)
        self.assertEqual(self.request("GET", path)["id"], trip_id)

        with Session.begin() as db:
            db.add(Run(trip_id=trip_id, stage="queued", id="pending-deletion-test"))
        self.request("DELETE", path, 409)
        with Session.begin() as db:
            db.get(Run, "pending-deletion-test").stage = "failed"

        self.request("DELETE", path, 204)
        self.assertEqual(self.request("GET", "/trips"), [])
        self.request("DELETE", path, 404)
        self.request("GET", path + "/versions/1", 404)
        self.request("POST", path + "/replan-drafts/" + draft["id"] + "/confirm", 404)
        self.assertEqual(self.request("GET", "/trips", auth=other), [preserved])
        with Session() as db:
            for model in (Draft, Run, Version):
                self.assertEqual(db.scalar(select(func.count()).select_from(model).where(model.trip_id == trip_id)), 0)

    def chat(self, text, previous=None, auth=None):
        previous = previous or {}
        return self.request("POST", "/trip-requirements/conversation", data={
            "text": text, "confirmed": previous.get("fields", {}), "previous_reply": previous.get("reply", ""),
        }, auth=auth)

    def test_chat_asks_only_for_missing_trip_requirements(self):
        result = self.chat("부산에 가고 싶어요")
        answers = [
            ("duration", "1박 2일"),
            ("start_date", "내일 출발"),
            ("daily_budget", "1인 하루 10만 원"),
            ("pace", "보통"),
            ("movement", "차 없이 대중교통"),
            ("luggage_storage", "짐 보관이 필요해요"),
            ("lodging_total", "숙박비 10만 원"),
            ("intercity_total", "왕복 교통비 5만 원"),
        ]
        questions = set()
        for topic, answer in answers:
            self.assertIsNone(result["proposal"])
            self.assertEqual(result["fields"]["pending_question"], topic)
            self.assertNotIn(result["reply"], questions)
            questions.add(result["reply"])
            result = self.chat(answer, result)
        self.assertIn("인기 많은 맛집 위주로", result["suggestions"])
        result = self.chat("추천대로 짜줘", result)
        proposal = result["proposal"]
        self.assertEqual(proposal["start_date"], self.start)
        self.assertEqual(proposal["budget"], 100_000)
        self.assertEqual(proposal["movement"], "transit")
        self.assertEqual(proposal["pace"], "balanced")
        self.assertTrue(proposal["luggage_storage"])
        self.assertEqual(proposal["lodging_total"], 100_000)
        self.assertEqual(proposal["intercity_total"], 50_000)
        self.assertTrue(proposal["include_lodging"] and proposal["include_intercity"])

    def test_chat_persists_only_chosen_preferences_and_applies_them_to_the_next_plan(self):
        first = self.chat("부산으로 여행 가고 싶어")
        requirements = "당일치기, 내일 출발, 하루 10만 원, 여유롭게, 대중교통, 짐 없어요, 교통비 없음"
        styled = self.chat(requirements + ", 카페 위주로, 걷기 적게", first)
        expected = {"interests": ["cafe"], "pace": "relaxed", "movement": "transit", "walk_limit": 30}
        self.assertEqual(styled["preference_offer"], expected)
        self.assertIsNone(self.chat("부산")["proposal"])

        self.request("PATCH", "/me/travel-preferences", 401, data=expected, auth={})
        self.request("PATCH", "/me/travel-preferences", 422, data={"walk_limit": 0})
        self.assertEqual(self.request("PATCH", "/me/travel-preferences", data=expected), expected)
        another_user = self.register("separate@example.com")
        self.assertIsNone(self.chat("부산", auth=another_user)["proposal"])

        next_trip = self.chat("부산으로 가고 싶어")
        self.assertEqual(next_trip["applied_preferences"], expected)
        self.assertIsNone(next_trip["proposal"])
        next_trip = self.chat(requirements, next_trip)
        with patch.object(Tools, "llm", return_value={
            "follow_up": {"topic": "people", "question": "저장한 취향을 반영했어요. 몇 분이 가세요?"},
        }):
            quiet = self.chat("부산으로 가고 싶어, " + requirements)
        self.assertNotIn("저장", quiet["reply"])
        self.assertEqual(quiet["proposal"]["interests"], ["cafe"])
        self.assertEqual(next_trip["preference_offer"], {})
        proposal = next_trip["proposal"]
        self.assertEqual({key: proposal[key] for key in expected}, expected)
        trip = self.request("POST", "/trips", 201, data=proposal)
        path = "/trips/" + trip["id"]
        run = self.request("POST", path + "/generation-runs", 202)
        self.assertEqual(self.request("GET", path + "/runs/" + run["id"])["stage"], "done")
        plan = self.request("GET", path + "/versions/1")["plan"]
        self.assertTrue(all(len(day["items"]) == 3 and day["walk"] <= 30 for day in plan["days"]))
        self.assertEqual({item["place"]["category"] for item in plan["days"][0]["items"]}, {"food", "cafe", "sight"})

        one_trip = self.chat("이번엔 많이 걸어도 돼", next_trip)
        self.assertEqual(one_trip["proposal"]["walk_limit"], 90)
        self.assertEqual(one_trip["preference_offer"], {})
        following = self.chat("모레", one_trip)
        self.assertEqual(following["proposal"]["walk_limit"], 90)
        self.assertEqual(following["preference_offer"], {})
        self.request("POST", "/trips", 201, data=following["proposal"])
        self.assertEqual(self.chat("부산, " + requirements)["proposal"]["walk_limit"], 30)

    def test_chat_short_request_can_generate_with_suggested_conditions(self):
        initial = self.chat("부산에서 카페 가고 싶어")
        self.assertNotIn("start_date", initial["fields"])
        self.assertIsNone(initial["proposal"])
        result = self.chat("내일 당일치기, 하루 10만 원, 보통 속도, 렌터카로 이동, 여행지 안에서만 운전", initial)
        self.assertIn("둘이 갈래요", result["suggestions"])
        self.assertEqual(result["question_source"], "rules")
        proposal = result["proposal"]
        self.assertEqual(proposal["movement"], "car")
        self.assertEqual(proposal["start_date"], self.start)
        self.assertEqual(proposal["start_date"], proposal["end_date"])
        self.assertEqual(proposal["interests"], ["cafe"])

        trip = self.request("POST", "/trips", 201, data=proposal)
        path = "/trips/" + trip["id"]
        run = self.request("POST", path + "/generation-runs", 202)
        self.assertEqual(self.request("GET", path + "/runs/" + run["id"])["stage"], "done")
        plan = self.request("GET", path + "/versions/1")["plan"]
        items = plan["days"][0]["items"]
        self.assertGreaterEqual(len(items), 3)
        self.assertEqual({item["place"]["category"] for item in items}, {"food", "cafe", "sight"})

    def test_full_day_prefers_popular_candidates_before_distance(self):
        c = Conditions.model_validate({**self.conditions, "end_date": self.start, "pace": "relaxed"})
        origin = (35.1, 129.1)
        nearby = Place("near", "가까운 식당", "food", 35.101, 129.1, True, (600, 1080), 5000, public_mentions=1)
        popular = Place("popular", "인기 식당", "food", 35.16, 129.1, True, (600, 1080), 5000, public_mentions=9)
        cafe = Place("cafe", "카페", "cafe", 35.112, 129.1, True, (600, 1080), 5000)
        sight = Place("sight", "명소", "sight", 35.115, 129.1, False, (600, 1080), 3000)
        tools = Mock()
        tools.route.return_value = Route(4, 4, 0, "walk", "TMAP 보행자 경로", 300)
        plan = generate_from_candidates(c, tools, [nearby, popular, cafe, sight], origin, lambda _: None)
        self.assertEqual({item["place"]["id"] for item in plan["days"][0]["items"]}, {"popular", "cafe", "sight"})

    def test_popularity_counts_recent_distinct_matching_blogs(self):
        now = datetime.now(timezone.utc)
        def document(blog, title, days_ago):
            return {"blogname": blog, "title": title, "contents": "부산 방문기",
                    "datetime": (now - timedelta(days=days_ago)).isoformat()}
        documents = [
            document("첫 블로그", "<b>해운대</b> 해변", 1),
            document("첫 블로그", "해운대 해변 후기", 2),
            document("둘째 블로그", "해운대 해변", 3),
            document("예전 블로그", "해운대 해변", 200),
            document("다른 블로그", "다른 가게", 1),
        ]
        place = Place("sight", "해운대 해변", "sight", 35.15, 129.16, False, None, 0)
        tools = Tools()
        with patch.object(tools, "call", return_value={"documents": documents}):
            scored = tools.with_public_mentions(place)
        self.assertEqual(scored.public_mentions, 2)
        self.assertIsNotNone(scored.popularity_checked_at)

    def test_chat_distinguishes_gemini_question_from_unmentioned_schedule_defaults(self):
        with patch.object(Tools, "llm", return_value={
            "start_date": self.start, "end_date": self.start, "arrival_time": "10:00",
            "departure_time": "18:00",
            "follow_up": {"topic": "people", "question": "이번 부산 나들이는 누구와 함께하세요?"},
        }):
            result = self.chat("부산에서 카페에 가고 싶어")
            complete = self.chat("내일 당일치기, 하루 10만 원, 여유롭게, 자가용, 서울역에서 출발", result)
        self.assertEqual(result["question_source"], "rules")
        self.assertEqual(result["analysis_source"], "gemini")
        self.assertTrue(set(result["fields"]).isdisjoint({"start_date", "end_date", "arrival_time", "departure_time"}))
        self.assertIsNone(result["proposal"])
        self.assertEqual(complete["question_source"], "gemini")
        self.assertIn("이번 부산 나들이는 누구와 함께하세요?", complete["reply"])
        self.assertEqual(self.chat("내일 11:00 도착, 둘이", complete)["fields"]["arrival_time"], "11:00")

    def test_chat_recovers_from_temporary_gemini_503(self):
        request = httpx.Request("POST", "https://generativelanguage.googleapis.com/")
        unavailable = httpx.Response(503, request=request)
        working = httpx.Response(200, request=request, json={
            "candidates": [{"content": {"parts": [{"text": '{"destination":"부산"}'}]}}],
        })
        client = Mock()
        client.request.side_effect = [unavailable, unavailable, working]
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-only"}), patch(
            "app.tools.httpx.Client"
        ) as provider, patch("app.tools.sleep") as retry_delay:
            provider.return_value.__enter__.return_value = client
            result = self.chat("부산")
        self.assertEqual(client.request.call_count, 3)
        self.assertEqual([args.args for args in retry_delay.call_args_list], [(1,), (2,)])
        self.assertEqual(result["analysis_source"], "gemini")
        self.assertIsNone(result["warning"])

    def test_conversation_uses_provider_key_only_on_server(self):
        sentinel = "server-test-key"
        provider = {"candidates": [{"content": {"parts": [{"text":
            '{"destination":"부산","api_key":"server-test-key"}'
        }]}}]}
        with patch.dict("os.environ", {"GEMINI_API_KEY": sentinel}), patch.object(
            Tools, "call", return_value=provider
        ) as call:
            result = self.chat("부산")
        self.assertEqual(call.call_args.kwargs["headers"], {"x-goog-api-key": sentinel})
        self.assertEqual(result["analysis_source"], "gemini")
        self.assertNotIn(sentinel, str(result))
        self.assertEqual(self.chat("부산")["analysis_source"], "rules")

    def test_plan_compares_complete_visit_orders_using_distance_before_time(self):
        c = Conditions.model_validate({**self.conditions, "end_date": self.start})
        origin = (35.0, 129.0)
        first = Place("first", "첫 카페", "cafe", 35.01, 129.0, True, (600, 1080), 5000)
        second = Place("second", "둘째 카페", "cafe", 35.02, 129.0, True, (600, 1080), 5000)
        a, b = (first.lat, first.lon), (second.lat, second.lon)
        routes = {(origin, a): (5, 600), (a, b): (5, 800), (origin, b): (10, 400), (b, a): (7, 300)}
        def route(start, end, movement, limit):
            minutes, distance = routes[start, end]
            return Route(minutes, minutes, 0, "walk", "TMAP 보행자 경로", distance)
        tools = Mock(route=route)
        item_a = make_item(first, origin, 600, c, tools)
        item_b = make_item(second, a, item_a["end"] + 15, c, tools)
        day = {"date": self.start, "fixed_cost": 0, "items": [item_a, item_b]}
        self.assertEqual(validate_day(c, day, 600, 1080), [])
        ordered = compare_day_orders(c, day, origin, tools, 300000)
        self.assertEqual([item["place"]["id"] for item in ordered["items"]], ["second", "first"])
        self.assertEqual(sum(item["route"]["distance_m"] for item in ordered["items"]), 700)
        self.assertEqual(ordered["route_orders_compared"], 2)
        item_a["place"]["hours"] = (600, 670)
        constrained = compare_day_orders(c, day, origin, tools, 300000)
        self.assertEqual([item["place"]["id"] for item in constrained["items"]], ["first", "second"])

    def test_route_provider_distance_and_duration_are_used_and_cached(self):
        tools = Tools()
        options = {"result": {"path": [
            {"info": {"totalTime": 12, "payment": 1500, "totalDistance": 3200}, "subPath": []},
            {"info": {"totalTime": 15, "payment": 1500, "totalDistance": 2400}, "subPath": []},
        ]}}
        origin, destination = (35.1, 129.1), (35.13, 129.13)
        with patch.dict("os.environ", {"ODSAY_API_KEY": "test-key", "TMAP_APP_KEY": "test-key"}):
            with patch.object(tools, "call", return_value=options) as provider:
                selected = tools.route(origin, destination, "transit", 45)
                self.assertEqual((selected.distance_m, selected.minutes), (2400, 15))
                self.assertEqual(tools.route(origin, destination, "transit", 45), selected)
                provider.assert_called_once()
            with patch.object(tools, "call", return_value={
                "features": [{"properties": {"totalDistance": 2600, "totalTime": 1820}}],
            }):
                walking = tools.route(origin, destination, "walk", 45)
                self.assertEqual((walking.distance_m, walking.minutes, walking.mode), (2600, 31, "walk"))

    def test_chat_remembers_answers_and_corrects_invalid_duration(self):
        initial = self.chat("바다로 가고 싶어")
        self.assertIsNone(initial["proposal"])
        destination = self.chat("부산으로 갈래요", initial)
        overlong = self.chat("4일", destination)
        self.assertIsNone(overlong["proposal"])
        self.assertIn("1~3일", overlong["reply"])
        dated = self.chat(f"{self.start}부터 1박2일, 둘이", overlong)
        result = self.chat("카페 위주로, 1인 하루 6만 원, 여유롭게, 자가용, 수원시청에서 출발, 숙박비 없음, 왕복 기름값 3만 원", dated)
        self.assertEqual(result["fields"]["start_date"], self.start)
        self.assertEqual(result["proposal"]["destination"], "부산")
        self.assertEqual(result["proposal"]["people"], 2)
        self.assertEqual(result["proposal"]["interests"], ["cafe"])
        self.assertEqual(result["proposal"]["budget"], 60000)
        self.assertEqual(result["proposal"]["end_date"], (
            datetime.fromisoformat(self.start).date() + timedelta(days=1)).isoformat())

    def test_opening_hours_respect_date_breaks_and_public_holidays(self):
        monday = datetime(2026, 12, 14).date()
        tuesday = monday + timedelta(days=1)
        holiday = datetime(2026, 12, 25).date()
        rule = "Tu-Su 09:00-12:00,13:00-18:00; PH off"
        self.assertEqual(rule_windows(rule, monday), ())
        self.assertEqual(rule_windows(rule, holiday), ())
        self.assertIsNone(rule_windows("09:00-18:00", holiday))
        windows = rule_windows(rule, tuesday)
        self.assertEqual(windows, ((540, 720), (780, 1080)))
        self.assertEqual(next_open_start(690, 60, windows), 780)
        self.assertIsNone(next_open_start(1050, 60, windows))

    def test_generation_accepts_unknown_hours_and_respects_known_hours(self):
        point = (35.16, 129.16)
        unknown = Place("unknown", "미확인 장소", "sight", *point, False, None, 0)
        closed = Place("closed", "휴무 명소", "sight", *point, False, None, 0,
                       hours_by_date={self.start: ()})
        split = Place("split", "영업시간 확인 식당", "food", *point, True, None, 5000,
                      hours_by_date={self.start: ((600, 720), (780, 1080))},
                      hours_source="공식 안내", hours_url="https://example.org/open")
        with patch.object(Tools, "opening_candidates", return_value=[unknown, closed, split]):
            path, run = self.generate({"end_date": self.start})
        self.assertEqual(run["stage"], "done", run)
        items = self.request("GET", path + "/versions/1")["plan"]["days"][0]["items"]
        by_id = {item["place"]["id"]: item for item in items}
        self.assertEqual(set(by_id), {"unknown", "split"})
        self.assertEqual((by_id["split"]["start"], by_id["split"]["end"]), (780, 840))
        self.assertEqual(by_id["split"]["place"]["hours_source"], "공식 안내")

    def test_free_walks_and_sightseeing_can_make_a_zero_budget_course(self):
        first = self.chat("부산 무료 산책 코스")
        result = self.chat("내일 당일치기, 혼자, 하루 0원, 여유롭게, 도보만, 짐 없어요, 교통비 없음", first)
        conditions = result["proposal"]
        self.assertEqual(conditions["visit_style"], "free_sights")
        self.assertEqual(conditions["budget"], 0)
        self.assertEqual(conditions["interests"], ["sight"])
        paid_sights = self.chat("유료 입장도 괜찮아요", result)
        self.assertEqual(paid_sights["proposal"]["visit_style"], "sights")

        path, run = self.generate(conditions)
        self.assertEqual(run["stage"], "done", run)
        day = self.request("GET", path + "/versions/1")["plan"]["days"][0]
        self.assertGreater(len(day["items"]), 0)
        self.assertEqual(day["total"], 0)
        for item in day["items"]:
            self.assertEqual(item["place"]["category"], "sight")
            self.assertEqual(item["place"]["admission"], "demo_free")
            self.assertEqual(item["place"]["price"], 0)

    def test_free_admission_requires_matching_location_or_public_walk_label(self):
        self.assertEqual(sight_admission("동백공원", "부산 해운대구")[0], "verified_free")
        self.assertEqual(sight_admission("동백공원", "경북 경주시"), (None, None))
        self.assertEqual(sight_admission("하천 산책로", "서울 강서구"), ("public_walk", None))
        self.assertEqual(sight_admission("수목원 산책로", "서울 강서구"), (None, None))

    def test_car_asks_for_departure_before_dates_and_estimates_round_trip(self):
        first = self.chat("부산에 자가용으로 가고 싶어요")
        self.assertEqual(first["fields"]["pending_question"], "trip_departure")
        self.assertNotIn("km", first["reply"])
        answered = self.chat("서울역이요", first)
        self.assertEqual(answered["fields"]["trip_departure"], "서울역")
        self.assertEqual(answered["fields"]["destination"], "부산")
        self.assertEqual(answered["fields"]["pending_question"], "duration")
        full = self.chat("내일 당일치기, 둘이, 하루 10만 원, 여유롭게, 카페 위주", answered)
        self.assertEqual(full["proposal"]["trip_departure"], "서울역")
        self.assertIsNone(full["proposal"]["intercity_drive_km"])
        combined = self.chat("서울역에서 출발해서 부산으로 자가용 여행")
        self.assertEqual(combined["fields"]["destination"], "부산")
        self.assertEqual(combined["fields"]["trip_departure"], "서울역")

        original_resolve = Tools.resolve
        def resolve(tools, name, *, nationwide=False):
            if name == "서울역":
                self.assertTrue(nationwide)
                return (37.55, 126.97)
            return original_resolve(tools, name, nationwide=nationwide)

        with patch.object(Tools, "resolve", resolve):
            path, run = self.generate(full["proposal"])
        self.assertEqual(run["stage"], "done", run)
        plan = self.request("GET", path + "/versions/1")["plan"]
        self.assertGreater(plan["intercity_drive_km"], 500)
        self.assertGreater(plan["intercity_fuel_cost"], 0)
        self.assertEqual(plan["days"][0]["fixed_cost"], plan["intercity_fuel_cost"])

        manual = self.chat("왕복 기름값 3만 원", full)
        self.assertTrue(manual["proposal"]["intercity_fuel_entered"])
        path, run = self.generate(manual["proposal"])
        self.assertEqual(run["stage"], "done", run)
        plan = self.request("GET", path + "/versions/1")["plan"]
        self.assertEqual(plan["days"][0]["fixed_cost"], 30_000)

    def test_daily_budget_includes_lodging_and_fuel_for_one_car(self):
        path, run = self.generate({
            "people": 3, "movement": "car", "budget": 100_000, "budget_scope": "group",
            "include_lodging": True, "lodging_total": 90_000,
            "include_intercity": True, "intercity_total": 6000, "intercity_drive_km": 120,
        })
        self.assertEqual(run["stage"], "done", run)
        plan = self.request("GET", path + "/versions/1")["plan"]
        self.assertEqual(sum(day["fixed_cost"] for day in plan["days"]), 113_000)
        for day in plan["days"]:
            fuel = sum(item["route"]["price"] for item in day["items"])
            places = sum(item["place"]["price"] * 3 for item in day["items"])
            self.assertGreater(fuel, 0)
            self.assertEqual(day["fuel_cost"], fuel)
            self.assertEqual(day["total"], day["fixed_cost"] + places + fuel)
            self.assertLessEqual(day["total"], 100_000)
        _, over_budget = self.generate({
            "movement": "car", "budget": 10_000, "budget_scope": "group",
            "include_lodging": True, "lodging_total": 90_000, "intercity_drive_km": 120,
        })
        self.assertEqual(over_budget["stage"], "failed")
        self.assertIn("예산", over_budget["error"])

    def test_recommendation_matches_saved_style_and_respects_photo_selection(self):
        path, run = self.generate({"end_date": self.start, "pace": "relaxed"})
        self.assertEqual(run["stage"], "done", run)
        viewer = self.register("matching-style@example.com")
        different = self.register("different-style@example.com")
        self.assertEqual(self.request("GET", "/me/profile"), {"nickname": ""})
        self.request("PUT", "/me/profile", 422, data={"nickname": "private@example.com"})
        self.assertEqual(self.request("PUT", "/me/profile", data={"nickname": "바다산책"}),
                         {"nickname": "바다산책"})
        self.assertEqual(self.request("GET", "/me/profile", auth=viewer), {"nickname": ""})
        style = {"interests": ["food", "cafe", "sight"], "movement": "transit", "pace": "relaxed"}
        self.request("PATCH", "/me/travel-preferences", data=style, auth=viewer)
        self.request("PATCH", "/me/travel-preferences", auth=different,
                     data={"interests": ["sight"], "movement": "car", "pace": "packed"})
        course = path + "/recommendation"
        publication = {"version": 1, "published": True}
        self.request("PUT", course, 409, data=publication)
        self.request("PUT", course + "/confirmation", 404, data={"version": 1}, auth=viewer)
        self.request("PUT", course + "/confirmation", data={"version": 1})
        cancel = course + "/confirmation?version=1"
        self.request("DELETE", cancel, 404, auth=viewer)
        self.request("DELETE", course + "/confirmation?version=2", 409)
        expected = {"confirmed_version": None, "published": False}
        self.assertEqual(self.request("DELETE", cancel), expected)
        self.assertEqual(self.request("GET", course), expected)
        self.assertEqual(self.request("GET", path)["current_version"], 1)
        self.assertEqual(self.request("DELETE", cancel), expected)
        self.request("PUT", course, 409, data=publication)
        self.request("PUT", course + "/confirmation", data={"version": 1})
        self.assertEqual(self.request("GET", "/recommendations", auth=viewer)["items"], [])
        shared = "11111111111111111111111111111111"
        private = "22222222222222222222222222222222"
        original = memory_jpeg()
        photo_data = b64encode(original).decode("ascii")
        for photo_id, caption in [(shared, "공유한 일기"), (private, "비공개 일기")]:
            self.request("PUT", f"{path}/memories/{photo_id}", 204,
                         data={"caption": caption, "photo": photo_data})
        share_path = f"{path}/memories/{shared}/sharing"
        self.request("PUT", share_path, 404, data={"shared": True, "confirmed_version": 1}, auth=viewer)
        self.request("PUT", share_path, 409, data={"shared": True})
        self.request("PUT", share_path, data={"shared": True, "confirmed_version": 1})
        # Exercise public access for photos that were stored by older releases.
        with Session.begin() as db:
            db.get(TripMemory, (path.split("/")[-1], shared)).photo = original
        self.request("PUT", course, data=publication)
        self.request("DELETE", cancel, 409)
        items = self.request("GET", "/recommendations", auth=viewer)["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["nickname"], "바다산책")
        self.assertNotIn("email", items[0])
        self.assertEqual(self.request("GET", "/recommendations", auth=different)["items"], [])
        public = "/recommendations/" + items[0]["id"]
        self.request("PUT", "/me/profile", data={"nickname": "노을산책"})
        details = self.request("GET", public, auth=viewer)
        self.assertEqual(details["nickname"], "노을산책")
        self.assertNotIn("email", details)
        signed_in = self.request("POST", "/auth/login", data={"email": "test@example.com", "password": "demo-test-password"})
        self.assertEqual(signed_in["nickname"], "노을산책")
        self.assertTrue(details["days"][0]["visits"])
        self.assertNotIn("date", details["days"][0])
        self.assertNotIn("trip_id", details)
        self.assertEqual(details["photos"], [{"id": shared, "caption": "공유한 일기"}])
        image = self.client.get(f"{public}/photos/{shared}", headers=viewer)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.headers["cache-control"], "private, no-store")
        self.assertEqual(image.headers["x-content-type-options"], "nosniff")
        with Image.open(BytesIO(image.content)) as result:
            self.assertEqual(result.size, (24, 36))
            self.assertEqual(len(result.getexif()), 0)
        self.assertEqual(self.client.get(public).status_code, 401)
        self.assertEqual(self.client.get(f"{public}/photos/{shared}").status_code, 401)
        self.request("GET", f"{public}/photos/{private}", 404, auth=viewer)
        self.request("GET", f"{public}/photos/{shared}", 404, auth=different)
        self.request("GET", f"{path}/memories/{shared}/photo", 404, auth=viewer)
        self.request("PUT", f"{path}/memories/{shared}/sharing", data={"shared": False})
        self.request("GET", f"{public}/photos/{shared}", 404, auth=viewer)
        self.assertEqual(self.request("GET", public, auth=viewer)["photos"], [])

        self.request("PUT", share_path, data={"shared": True, "confirmed_version": 1})
        self.request("PUT", course, data={"version": 1, "published": False})
        self.request("GET", public, 404, auth=viewer)
        self.request("GET", f"{public}/photos/{shared}", 404, auth=viewer)
        self.request("PUT", course, data=publication)
        self.assertEqual(self.request("GET", public, auth=viewer)["photos"], [])
        self.request("PUT", share_path, data={"shared": True, "confirmed_version": 1})
        first = self.request("GET", path + "/versions/1")["plan"]["days"][0]["items"][0]["id"]
        self.request("PATCH", path + "/items/" + first, data={"base_version": 1, "completed": True, "locked": False})
        self.assertEqual(self.request("GET", public, auth=viewer), details)
        self.request("PUT", course, 409, data=publication)
        self.request("PUT", course + "/confirmation", data={"version": 2})
        self.request("GET", public, 404, auth=viewer)
        self.request("PUT", share_path, 409, data={"shared": True, "confirmed_version": 1})
        self.request("PUT", course, data={"version": 2, "published": True})
        self.assertEqual(self.request("GET", public, auth=viewer)["photos"], [])
        self.request("PUT", share_path, data={"shared": True, "confirmed_version": 2})
        self.request("DELETE", path, 204)
        self.request("GET", f"{public}/photos/{shared}", 404, auth=viewer)

    def test_memory_photo_roundtrip_ownership_and_trip_deletion(self):
        trip = self.request("POST", "/trips", 201, data=self.conditions)["id"]
        other = self.register("memory-other@example.com")
        memory_id = "aabbccddeeff00112233445566778899"
        path = f"/trips/{trip}/memories/{memory_id}"
        original = memory_jpeg()
        with Image.open(BytesIO(original)) as photo:
            self.assertIn(34853, photo.getexif())
        payload = {"caption": " 경주의 저녁 🌙 ", "photo": b64encode(original).decode("ascii")}
        self.request("PUT", path, 422, data={**payload, "photo": "not-an-image"})
        self.request("PUT", path, 422, data={**payload, "photo": "/9j/2Q=="})
        self.request("PUT", path, 404, data=payload, auth=other)
        self.request("PUT", path, 204, data=payload)
        self.request("PUT", path, 204, data=payload)
        feed = self.request("GET", f"/memories?trip_id={trip}")
        self.assertEqual(len(feed["items"]), 1)
        self.assertEqual(feed["items"][0]["id"], memory_id)
        self.assertEqual(feed["items"][0]["caption"], "경주의 저녁 🌙")
        self.assertNotIn("photo", feed["items"][0])
        self.assertEqual(self.request("GET", "/memories")["items"], feed["items"])
        self.assertEqual(self.request("GET", "/memories", auth=other)["items"], [])
        self.request("GET", f"/memories?trip_id={trip}", 404, auth=other)
        self.request("GET", path + "/photo", 404, auth=other)
        image = self.client.get(path + "/photo", headers=self.auth)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.headers["content-type"], "image/jpeg")
        with Image.open(BytesIO(image.content)) as result:
            self.assertEqual(result.size, (24, 36))
            self.assertEqual(len(result.getexif()), 0)
        self.request("DELETE", f"/trips/{trip}", 204)
        self.assertEqual(self.request("GET", "/memories")["items"], [])
        self.request("GET", path + "/photo", 404)

    def test_map_routes_follow_saved_visits_and_respect_ownership(self):
        path, run = self.generate({"end_date": self.start})
        self.assertEqual(run["stage"], "done", run)
        before = self.request("GET", path + "/versions/1")
        entries = before["plan"]["days"][0]["items"]
        first = entries[0]["place"]
        second = entries[1]["place"]
        intermediate = [first["lat"] + 0.0001, first["lon"] + 0.0003]
        points = [[first["lat"], first["lon"]], intermediate, [second["lat"], second["lon"]]]
        route = {"status": "ok", "paths": [points], "source": "카카오맵"}
        url = path + "/versions/1/route-map?day="
        environment = {"KAKAO_MAP_JAVASCRIPT_KEY": "sdk-key-for-test", "KAKAO_REST_API_KEY": "server-only-test-key"}
        with patch.dict("os.environ", environment), patch.object(
            Tools, "map_route", side_effect=[route, {"status": "unavailable", "paths": []}]
        ) as lookup:
            result = self.request("GET", url + self.start)
            self.assertEqual(result["kakao_map_javascript_key"], "sdk-key-for-test")
            self.assertNotIn("server-only-test-key", str(result))
            self.assertEqual(result["segments"][0]["paths"][0], points)
            self.assertEqual((result["segments"][0]["from"], result["segments"][0]["to"]), (1, 2))
            self.assertEqual(result["segments"][1]["paths"], [])
            self.assertEqual(lookup.call_args_list[0].args[:2],
                             ((first["lat"], first["lon"]), (second["lat"], second["lon"])))
        self.request("GET", url + self.start, 404, auth=self.register("map-other@example.com"))
        self.request("GET", url + self.conditions["end_date"], 422)
        self.assertEqual(self.request("GET", path + "/versions/1"), before)

    def test_map_route_keeps_provider_geometry_and_does_not_connect_missing_steps(self):
        origin, destination = (35.16, 129.16), (35.17, 129.17)
        points = [[129.16, 35.16], [129.165, 35.161], [129.17, 35.17]]
        steps = [{"path": {"points": points}}, {"properties": {"distance": 75}}]
        payload = {"status": "OK", "routes": [{"steps": steps}]}
        with patch.dict("os.environ", {"KAKAO_REST_API_KEY": "test-key"}), patch.object(
            Tools, "route_lookup", return_value=payload
        ):
            result = Tools().map_route(origin, destination, "transit")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["paths"], [[[35.16, 129.16], [35.161, 129.165], [35.17, 129.17]]])
        self.assertEqual(result["source"], "카카오맵")
        self.assertEqual(Tools().map_route(origin, destination, "transit")["status"], "unavailable")

    def test_weather_transit_and_luggage_are_in_the_saved_course(self):
        trip = self.request("POST", "/trips", 201, data={
            **self.conditions, "end_date": self.start, "luggage_storage": True,
        })
        path = "/trips/" + trip["id"]
        route = Route(12, 4, 1500, "transit", "ODsay 대중교통 경로", 1200, bus_minutes=12)
        with patch.object(Tools, "transit_route", return_value=route), patch.object(
            Tools, "luggage_storage", return_value={"name": "해운대역 물품보관함"}
        ):
            run = self.request("POST", path + "/generation-runs", 202)
            self.assertEqual(self.request("GET", path + "/runs/" + run["id"])["stage"], "done")
        plan = self.request("GET", path + "/versions/1")["plan"]
        self.assertEqual(plan["luggage_storage"]["name"], "해운대역 물품보관함")
        items = plan["days"][0]["items"]
        self.assertEqual(items[0]["route"]["from_name"], self.conditions["accommodation"])
        self.assertEqual(items[1]["route"]["from_name"], items[0]["place"]["name"])
        self.assertEqual(items[1]["route"]["bus_minutes"], 12)

        daily = {"time": [self.start], "weather_code": [61], "temperature_2m_min": [8.0],
                 "temperature_2m_max": [12.0], "precipitation_sum": [0.0],
                 "precipitation_probability_max": [40]}
        with patch.dict("os.environ", {"WEATHER_PROVIDER": "open_meteo"}), patch.object(
            Tools, "call", return_value={"daily": daily}
        ):
            result = self.request("GET", path + "/weather?day=" + self.start)
        self.assertEqual(result["weather_code"], 61)
        self.assertEqual(result["temperature_2m_max"], 12.0)
        self.assertEqual(result["precipitation_probability_max"], 40)
        self.assertTrue(result["rain"])

    def test_replan_preserves_completed_and_fixed_items(self):
        path, run = self.generate()
        self.assertEqual(run["stage"], "done", run)
        first = self.request("GET", path + "/versions/1")
        day = first["plan"]["days"][0]
        by_category = {item["place"]["category"]: item for item in day["items"]}
        sight, food, cafe = (by_category[key] for key in ("sight", "food", "cafe"))
        self.request("PATCH", path + "/items/" + sight["id"], data={
            "completed": True, "locked": False, "base_version": 1,
        })
        current = self.request("PATCH", path + "/items/" + cafe["id"], data={
            "completed": False, "locked": True, "base_version": 2,
        })
        change = self.request("POST", path + "/replan-drafts", 201, data={
            "day": self.start, "request": food["place"]["name"] + " 대신 다른 곳으로 바꿔줘",
            "starting_place": food["place"]["name"],
        })
        old, new = current["plan"]["days"][0]["items"], change["after"]["days"][0]["items"]
        positions = {item["id"]: index for index, item in enumerate(old)}
        for preserved in (sight, cafe):
            index = positions[preserved["id"]]
            self.assertEqual(old[index], new[index])
        food_index = positions[food["id"]]
        self.assertNotEqual(old[food_index]["place"]["id"], new[food_index]["place"]["id"])


    def test_replacement_previews_alternatives_until_user_confirms(self):
        path, run = self.generate()
        self.assertEqual(run["stage"], "done", run)
        original = self.request("GET", path + "/versions/1")["plan"]
        old = original["days"][0]["items"][0]
        place = old["place"]
        candidates = [
            Place(id, name, place["category"], place["lat"], place["lon"], place["indoor"], (0, 1440), 0)
            for id, name in (("alt-a", "첫 번째 대체 장소"), ("alt-b", "두 번째 대체 장소"))
        ]
        endpoint = f"{path}/items/{old['id']}/replacement-drafts"
        locked = original["days"][0]["items"][1]
        locked_version = self.request("PATCH", f"{path}/items/{locked['id']}", data={
            "completed": False, "locked": True, "base_version": 1,
        })
        self.request("POST", f"{path}/items/{locked['id']}/replacement-drafts", 422, data={"base_version": 2})
        unknown = Place("alt-unknown", "운영시간 미확인", place["category"], place["lat"], place["lon"],
                        place["indoor"], None, 0)
        with patch.object(Tools, "candidates", return_value=[unknown, *candidates]), patch.object(
            Tools, "route", return_value=Route(0, 0, 0, "walk", "테스트 경로", 0),
        ):
            first = self.request("POST", endpoint, 201, data={"base_version": 2})
            second = self.request("POST", endpoint, 201, data={"base_version": 2, "excluded_place_ids": ["alt-unknown", "alt-a"]})
            self.request("POST", endpoint, 422, data={"base_version": 2, "excluded_place_ids": ["alt-unknown", "alt-a", "alt-b"]})
        self.assertEqual(first["candidate"]["place"]["id"], "alt-unknown")
        self.assertEqual(second["candidate"]["place"]["id"], "alt-b")
        self.assertEqual(self.request("GET", path)["current_version"], 2)
        new = self.request("POST", f"{path}/replan-drafts/{second['id']}/confirm")
        self.assertEqual(new["number"], 3)
        self.assertEqual(new["plan"]["days"][0]["items"][0]["place"]["id"], "alt-b")
        self.assertEqual(new["plan"]["days"][0]["items"][1], locked_version["plan"]["days"][0]["items"][1])
        self.assertEqual(new["plan"]["days"][1:], original["days"][1:])
        self.request("POST", endpoint, 409, data={"base_version": 2})
        self.request("POST", f"{path}/replan-drafts/{first['id']}/confirm", 409)



if __name__ == "__main__":
    unittest.main()
