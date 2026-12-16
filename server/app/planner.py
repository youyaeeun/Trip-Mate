from copy import deepcopy
from dataclasses import asdict
from datetime import date, datetime, timedelta
from itertools import permutations
from math import ceil
import re
from zoneinfo import ZoneInfo
from os import getenv

from .db import new_id
from .opening_hours import visit_windows, next_open_start
from .tools import FUEL_KM_PER_LITER, FUEL_PRICE_PER_LITER, ProviderError, Tools, fuel_cost

KOREA = ZoneInfo("Asia/Seoul")
BUFFER = 15
PACE_VISITS = {"relaxed": 3, "balanced": 4, "packed": 5}
DAY_CATEGORIES = ("sight", "food", "cafe")
DURATION = {"food": 60, "cafe": 45, "sight": 60}
CATEGORIES = {"food": ("맛집", "식당", "음식"), "cafe": ("카페", "커피"),
              "sight": ("관광", "산책", "명소", "박물관")}
QUESTIONS = {
    "destination": "국내 어느 지역으로 여행하시나요?",
    "start_date": "여행 시작일은 언제인가요?",
    "end_date": "여행 종료일은 언제인가요?",
    "people": "본인을 포함해 총 몇 명인가요?",
    "arrival_time": "여행지에 몇 시에 도착하나요?",
    "departure_time": "여행지에서 몇 시에 출발하나요?",
    "accommodation": "숙소 또는 일정을 시작할 장소는 어디인가요?",
    "budget": "예산은 몇 원인가요?",
    "budget_period": "하루 기준인가요, 여행 전체 기준인가요?",
    "budget_scope": "1인 기준인가요, 일행 전체 기준인가요?",
    "include_lodging": "숙박비를 예산에 포함하나요?",
    "include_intercity": "지역 간 교통비를 예산에 포함하나요?",
    "interests": "맛집·카페·관광 중 어디에 관심이 있나요?",
    "movement": "자가용·대중교통·도보 중 어떤 이동을 원하나요?",
    "walk_limit": "하루 최대 몇 분까지 걸을 수 있나요?",
}


def extract_requirements(text, preferences, *, context=None):
    fields = dict(preferences)
    if context is None and "부산" in text:
        fields["destination"] = "부산"
    dates = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", text)
    if dates:
        fields["start_date"] = dates[0]
        if len(dates) > 1:
            fields["end_date"] = dates[1]
        else:
            duration = re.search(r"([1-3])\s*일", text)
            if duration:
                try:
                    fields["end_date"] = (date.fromisoformat(dates[0]) + timedelta(
                        days=int(duration[1]) - 1)).isoformat()
                except ValueError:
                    pass
    count = re.search(r"(친구\s*|총\s*)?(\d+|한|두|세|네)\s*명", text)
    if count:
        raw = count[2]
        fields["people"] = int(raw) if raw.isdigit() else {"한": 1, "두": 2, "세": 3, "네": 4}[raw]
        if count[1] and count[1].startswith("친구") and re.match(r"\s*(?:과|이랑|하고|와)", text[count.end():]):
            fields["people"] += 1
    budget_text = text if context is None else re.sub(
        r"(?:숙박비|지역 간 교통비)\s*(?:는|:)?\s*[\d,]+\s*(?:만|천)?\s*원", "", text)
    amount = re.search(r"([0-9][0-9,]*(?:\.\d+)?)\s*(만|천)?\s*원", budget_text)
    if amount:
        fields["budget"] = int(float(amount[1].replace(",", "")) * {"만": 10000, "천": 1000, None: 1}[amount[2]])
    daily_budget = ("하루" in text or "일일" in text) if context is None else re.search(
        r"(?:하루|일일)\s*(?:기준|예산|[\d,.]+\s*(?:만|천)?\s*원)", budget_text)
    if daily_budget:
        fields["budget_period"] = "day"
    elif re.search(r"전체 예산|총\s*예산|여행 전체", budget_text):
        fields["budget_period"] = "trip"
    if re.search(r"(1인|인당|한 사람당)", text):
        fields["budget_scope"] = "person"
    elif re.search(r"(일행|그룹|전체 인원)\s*(전체|기준)?", text):
        fields["budget_scope"] = "group"
    interests = [category for category, words in CATEGORIES.items() if any(w in text for w in words)]
    if interests:
        fields["interests"] = interests
    for field, pattern in {
        "arrival_time": r"(\d{1,2}:\d{2})\s*(?:에\s*)?도착",
        "departure_time": r"(\d{1,2}:\d{2})\s*(?:에\s*)?(?:출발|귀가)",
        "accommodation": r"숙소\s*(?:는|:|=)\s*([^,\n.]+)",
        "walk_limit": r"(?:도보|걷기)\s*(?:최대\s*)?(\d{1,3})\s*분",
    }.items():
        if match := re.search(pattern, text):
            value = match[1].strip()
            fields[field] = int(value) if field == "walk_limit" else value.zfill(5) if field.endswith("time") else value
    for field, label in [("include_lodging", "숙박비"), ("include_intercity", "지역 간 교통비")]:
        if match := re.search(rf"{label}\s*(?:는|:)?\s*(포함|제외|미포함)", text):
            fields[field] = match[1] == "포함"
    if "대중교통" in text or re.search(r"(많이 걷|도보 최소|걷기 싫)", text):
        fields["movement"] = "transit"
    elif re.search(r"(도보만|도보 위주|걸어서)", text):
        fields["movement"] = "walk"

    warning = None
    follow_up = None
    source = "rules"
    try:
        extra_keys = ("lodging_total", "intercity_total", "pace") if context is not None else ()
        question_instruction = (
            "pace는 relaxed(여유), balanced(보통), packed(알차게)입니다. "
            "이미 알고 있는 취향은 자연스럽게 참고하고, 취향을 저장하거나 반영했다는 설명은 하지 마세요. "
            "오래 알고 지낸 친구에게 말하듯 편안한 해요체 존댓말을 쓰세요. "
            "이전 제안이나 저장된 취향을 이번 대화에서 확인된 값으로 복사하지 마세요. "
            "목적지, 관심사, 인원, 일정 속도 순서로 비어 있는 "
            "필요한 항목 하나에 대해 한국어로 친절하게 질문하세요. 장소의 구체적인 정보는 단정하지 마세요. "
            "인원 질문은 혼자 떠나는지, 함께 떠난다면 본인 포함 몇 명인지 자연스럽게 물으세요. "
            "질문은 follow_up 객체에 topic(destination/interests/people/pace)과 question으로 담으세요. "
            if context is not None else ""
        )
        extracted = Tools().llm(
            "사용자 문장을 여행 조건 JSON 객체로 변환하세요. 명시된 값만 쓰고 모르면 키를 생략하세요. "
            "날짜 YYYY-MM-DD, 시각 HH:MM, 본인 포함 people, 정수 budget, "
            "budget_period day/trip, budget_scope person/group, include_lodging/include_intercity boolean, "
            "interests food/cafe/sight 배열, movement walk/transit/car, walk_limit 도보 분. "
            "이전 안내는 짧은 답변의 맥락으로만 참고하고 제안된 값을 사용자의 답으로 취급하지 마세요. "
            "여행 조건 키: " + ", ".join((*QUESTIONS, *extra_keys)) + ". " + question_instruction,
            {"text": text, **(context or {})}, fast_reply=context is not None,
        )
        if extracted:
            if context is not None and isinstance(extracted.get("follow_up"), dict):
                follow_up = extracted["follow_up"]
            for key, value in extracted.items():
                if key == "pace" and value not in tuple(PACE_VISITS):
                    continue
                if (key in QUESTIONS or key in extra_keys) and value is not None:
                    fields[key] = value
                    source = "gemini"
    except ProviderError:
        warning = ("AI 응답을 받을 수 없어 기본 질문으로 이어가고 있어요." if context is not None
                   else "답변을 준비하는 데 문제가 있었어요. 아래 조건이 맞는지 확인해 주세요.")
    return fields, warning, follow_up, source


def analyze(text, preferences):
    fields, warning, _, source = extract_requirements(text, preferences)
    questions = [message for key, message in QUESTIONS.items() if key not in fields]
    if questions:
        try:
            response = Tools().llm(
                "여행 상담사로서 누락된 정보를 알아내는 한국어 질문을 최대 3개 만들어 주세요. "
                "이미 확인된 정보는 다시 묻지 마세요. JSON 형식 {\"questions\":[\"질문\"]}으로 답하세요.",
                {"confirmed": fields, "missing": questions, "conversation": text},
            )
            suggested = (response or {}).get("questions")
            if isinstance(suggested, list) and suggested and all(isinstance(q, str) for q in suggested):
                questions = suggested[:3]
                source = "gemini"
        except ProviderError:
            pass
    return {"fields": fields, "questions": questions, "warning": warning, "analysis_source": source}


def minute(value):
    return value.hour * 60 + value.minute


def limits(c, day):
    earliest = minute(c.arrival_time) if day == c.start_date else 9 * 60
    latest = minute(c.departure_time) if day == c.end_date else 21 * 60
    return earliest, latest


def budget_limit(c):
    return c.budget * (c.people if c.budget_scope == "person" else 1)


def allocated_cost(total, days, index):
    quotient, remainder = divmod(total, days)
    return quotient + int(index < remainder)


def fixed_cost(c, index):
    days = (c.end_date - c.start_date).days + 1
    intercity = c.intercity_total if c.include_intercity else 0
    if c.movement == "car" and c.intercity_drive_km is not None and not c.intercity_fuel_entered:
        intercity += fuel_cost(c.intercity_drive_km * 1000)
    return (allocated_cost(c.lodging_total if c.include_lodging else 0, days, index)
            + allocated_cost(intercity, days, index))


def transport_cost(mode, price, people):
    return price if mode == "car" else price * people


def coords(place):
    return place["lat"], place["lon"]


def make_item(place, origin, earliest, c, tools, *, item_id=None, day=None, duration=None, preferred_start=0):
    route = tools.route(origin, (place.lat, place.lon), c.movement, c.walk_limit)
    length = duration if duration is not None else DURATION[place.category]
    earliest = max(earliest + route.minutes, 690 if place.category == "food" else 0, preferred_start)
    windows = visit_windows(place.hours_by_date, place.hours, day)
    start = next_open_start(earliest, length, windows)
    if start is None:
        return None
    return {
        "id": item_id or new_id(), "place": asdict(place), "start": start,
        "end": start + length, "route": asdict(route),
        "cost": place.price * c.people + transport_cost(route.mode, route.price, c.people),
        "completed": False, "locked": False,
    }


def validate_day(c, day, earliest, latest, *, allow_empty=False):
    problems = []
    walked = 0
    cost = day["fixed_cost"]
    ready = earliest
    for item in day["items"]:
        route = item["route"]
        place = item["place"]
        if (item["start"] < ready + route["minutes"] or item["end"] > latest
                or item["end"] <= item["start"]):
            problems.append("방문·이동·휴식 시간이 맞지 않습니다.")
        windows = visit_windows(place.get("hours_by_date"), place.get("hours"), day["date"])
        if not item.get("completed") and windows is not None and not any(
            opening <= item["start"] and item["end"] <= closing for opening, closing in windows
        ):
            problems.append(f"{place['name']}의 운영시간을 벗어났습니다.")
        if c.visit_style != "mixed" and place["category"] != "sight":
            problems.append("관광과 산책 장소만 코스에 넣어 주세요.")
        if c.visit_style == "free_sights" and (place["price"] != 0 or place.get("admission") not in (
                "verified_free", "public_walk", "demo_free",
        )):
            problems.append("무료 코스에 넣을 수 있는 장소인지 확인해 주세요.")
        if c.movement == "walk" and route["mode"] != "walk":
            problems.append("도보 전용 조건을 벗어났습니다.")
        walked += route["walk"]
        cost += item["cost"]
        ready = item["end"] + BUFFER
    if walked > c.walk_limit:
        problems.append("하루 도보 제한을 초과합니다.")
    if c.budget_period == "day" and cost > budget_limit(c):
        problems.append("하루 예산을 초과합니다.")
    if not day["items"] and not allow_empty:
        problems.append("현재 조건에서 방문할 장소를 배치하지 못했습니다.")
    day["walk"] = walked
    day["total"] = cost
    return list(dict.fromkeys(problems))


def finish_plan(c, days):
    cost = sum(day["total"] for day in days)
    if c.budget_period == "trip" and cost > budget_limit(c):
        raise ValueError("여행 전체 예산을 초과합니다. 예산 또는 포함 비용을 확인해 주세요.")
    notes = []
    if any("추정" in item["route"]["source"] for day in days for item in day["items"]):
        notes.append("경로 API 응답이 없는 구간은 좌표를 바탕으로 거리와 시간을 추정했어요.")
    if any(item["place"].get("admission") == "public_walk" for day in days for item in day["items"]):
        notes.append("일부 공개 산책로는 입장료가 없을 것으로 예상돼요. 시설 이용료와 현장 개방 여부를 확인해 주세요.")
    if c.movement == "car":
        notes.append(f"기름값은 차량 1대, 연비 {FUEL_KM_PER_LITER}km/L, 리터당 {FUEL_PRICE_PER_LITER:,}원 기준 추정이에요.")
    for day in days:
        routes = [item["route"] for item in day["items"]]
        travel_cost = sum(transport_cost(route["mode"], route["price"], c.people) for route in routes)
        fuel = sum(route["price"] for route in routes if route["mode"] == "car")
        day["transport_cost"] = travel_cost
        day["fuel_cost"] = fuel
        distances = [route.get("distance_m") for route in routes]
        day["travel_minutes"] = sum(route["minutes"] for route in routes)
        day["distance_m"] = sum(distances) if all(value is not None for value in distances) else None
        day["distance_estimated"] = any("추정" in route["source"] for route in routes)
    return {"days": days, "total": cost, "warnings": notes}


def route_score(items):
    routes = [item["route"] for item in items]
    return (
        sum("추정" in route["source"] for route in routes),
        sum(route["distance_m"] for route in routes),
        sum(route["minutes"] for route in routes),
    )


def compare_day_orders(c, day, origin, tools, budget):
    items = day["items"]
    if len(items) < 2 or any(item["route"].get("distance_m") is None for item in items):
        return day
    earliest, latest = limits(c, date.fromisoformat(day["date"]))
    best, best_score = day, route_score(items)
    alternatives = 0
    for order in permutations(items):
        if order == tuple(items):
            continue
        position, ready = origin, earliest
        ordered_items = []
        for item in order:
            place = item["place"]
            destination = coords(place)
            route = tools.route(position, destination, c.movement, c.walk_limit)
            if route.distance_m is None:
                break
            length = item["end"] - item["start"]
            windows = visit_windows(place.get("hours_by_date"), place.get("hours"), day["date"])
            earliest_visit = max(ready + route.minutes, 690 if place["category"] == "food" else 0)
            start = next_open_start(earliest_visit, length, windows)
            if start is None or start + length > latest:
                break
            end = start + length
            ordered_items.append({
                **item, "start": start, "end": end, "route": asdict(route),
                "cost": place["price"] * c.people + transport_cost(route.mode, route.price, c.people),
            })
            position, ready = destination, end + BUFFER
        else:
            candidate = {**day, "items": ordered_items}
            if validate_day(c, candidate, earliest, latest) or candidate["total"] > budget:
                continue
            alternatives += 1
            score = route_score(ordered_items)
            if score < best_score:
                best, best_score = candidate, score
    return {**best, "route_orders_compared": alternatives + 1}


def finish_generated_plan(c, days, origin, tools):
    remaining = budget_limit(c) - sum(day["total"] for day in days)
    improved = []
    for day in days:
        budget = day["total"] + remaining if c.budget_period == "trip" else budget_limit(c)
        best = compare_day_orders(c, day, origin, tools, budget)
        remaining += day["total"] - best["total"]
        improved.append(best)
    plan = finish_plan(c, improved)
    if any(lacks_full_day_mix(c, day) for day in improved):
        plan["warnings"].append("일부 날짜는 이동·시간·예산 조건에 맞춰 방문 종류나 수를 줄였어요.")
    return plan


def lacks_full_day_mix(c, day):
    earliest, latest = limits(c, date.fromisoformat(day["date"]))
    categories = {item["place"]["category"] for item in day["items"]}
    return c.visit_style == "mixed" and latest - earliest >= 360 and not set(DAY_CATEGORIES).issubset(categories)


def describe_routes(day, tools, origin, origin_name, walk_limit, changed=None):
    for item in day["items"]:
        place = item["place"]
        destination = coords(place)
        if changed is None or item["id"] in changed:
            route = item["route"]
            route["from_name"] = origin_name
            route["from_lat"], route["from_lon"] = origin
            if route.get("bus_minutes") is None and origin != destination:
                transit = tools.transit_route(origin, destination, walk_limit)
                if transit and transit.bus_minutes is not None:
                    route["bus_minutes"] = transit.bus_minutes
        origin, origin_name = destination, place["name"]


def generate(c, tools, stage):
    tools.destination = c.destination
    stage("searching")
    origin = tools.resolve(c.accommodation)
    if c.movement == "car" and c.trip_departure and not c.intercity_fuel_entered:
        try:
            departure = origin if c.trip_departure == c.accommodation else tools.resolve(
                c.trip_departure, nationwide=True,
            )
        except ProviderError:
            raise ValueError("자가용 출발지를 찾지 못했어요. 출발 도시나 역 이름을 확인해 주세요.") from None
        route = tools.route(departure, origin, "car", c.walk_limit)
        distance = ceil(2 * route.distance_m / 1000)
        c = c.model_copy(update={"intercity_drive_km": distance})
    categories = DAY_CATEGORIES if c.visit_style == "mixed" else ("sight",)
    dates = [c.start_date + timedelta(days=offset) for offset in range((c.end_date - c.start_date).days + 1)]
    candidates = tools.opening_candidates(categories, origin, dates, popularity=True, free=c.visit_style == "free_sights")
    if not candidates:
        raise ValueError("조건에 맞는 장소를 찾지 못했어요. 날짜나 여행지를 바꿔 주세요.")
    lodging = []
    if c.suggest_lodging and (c.visit_style != "free_sights" or c.end_date != c.start_date) and getenv("KAKAO_REST_API_KEY"):
        try:
            lodging = tools.candidates(("lodging",), origin, popularity=True)
        except ProviderError:
            pass
    plan = None
    enough_categories = c.visit_style != "mixed" or all(
        set(DAY_CATEGORIES) <= {place.category for place in candidates
                                if (windows := visit_windows(place.hours_by_date, place.hours, day.isoformat())) is None or windows}
        for day in dates
    )
    if enough_categories and getenv("GEMINI_API_KEY"):
        try:
            plan = generate_with_gemini(c, tools, candidates, origin, stage)
        except ValueError:
            pass
    source = "gemini" if plan is not None else "rules"
    if plan is None:
        plan = generate_from_candidates(c, tools, candidates, origin, stage)
    plan["generation_source"] = source
    if c.movement == "car" and c.trip_departure:
        plan["trip_departure"] = c.trip_departure
        if c.intercity_drive_km is not None:
            plan["intercity_drive_km"] = c.intercity_drive_km
            if not c.intercity_fuel_entered:
                plan["intercity_fuel_cost"] = fuel_cost(c.intercity_drive_km * 1000)
    if lodging:
        plan["lodging"] = asdict(lodging[0])
    if c.movement != "car" and c.luggage_storage:
        try:
            storage = tools.luggage_storage(origin)
        except ProviderError:
            storage = None
        plan["luggage_storage"] = storage or {"status": "unavailable", "area": c.accommodation}
    for day in plan["days"]:
        describe_routes(day, tools, origin, c.accommodation, c.walk_limit)
    return plan


def generate_from_candidates(c, tools, candidates, origin, stage):
    stage("planning")
    days, used = [], set()
    left = budget_limit(c) - sum(fixed_cost(c, i) for i in range((c.end_date - c.start_date).days + 1))
    for index in range((c.end_date - c.start_date).days + 1):
        day = c.start_date + timedelta(days=index)
        earliest, latest = limits(c, day)
        result = {"date": day.isoformat(), "items": [], "fixed_cost": fixed_cost(c, index)}
        position, ready = origin, earliest
        used_today = set()
        day_reasons = []
        # Put sights before lunch when possible, then leave time for a café.
        visit_limit = PACE_VISITS.get(c.pace, 3)
        if c.visit_style != "mixed":
            order = ("sight",) * visit_limit
        elif latest - earliest >= 360:
            order = (*DAY_CATEGORIES, *dict.fromkeys((*c.interests, *DAY_CATEGORIES)))
        else:
            order = tuple(dict.fromkeys((*c.interests, *DAY_CATEGORIES)))
        for category in order:
            if len(result["items"]) >= visit_limit:
                break
            options = [p for p in candidates if p.category == category and p.id not in used_today
                       and ((windows := visit_windows(p.hours_by_date, p.hours, day.isoformat())) is None or windows)]
            options.sort(key=lambda p: (p.id in used,
                                        p.category == "sight" and p.admission != "verified_free",
                                        p.category == "sight" and p.admission is None,
                                        -(p.public_mentions or 0),
                                        p.category == "sight" and p.indoor is True,
                                        round(abs(p.lat - position[0]) + abs(p.lon - position[1]), 2)))
            for place in options[:4]:
                item = make_item(place, position, ready, c, tools, day=day.isoformat())
                if item is None:
                    continue
                result["items"].append(item)
                problems = validate_day(c, result, earliest, latest)
                if c.budget_period == "trip" and item["cost"] > left:
                    problems.append("여행 전체 예산을 초과합니다.")
                if problems:
                    day_reasons.extend(problems)
                    result["items"].pop()
                    continue
                used.add(place.id)
                used_today.add(place.id)
                left -= item["cost"]
                position, ready = (place.lat, place.lon), item["end"] + BUFFER
                break
        if not result["items"]:
            detail = " ".join(dict.fromkeys(day_reasons))
            raise ValueError(f"{day.isoformat()}에 배치할 장소가 없습니다. {detail} 시간·예산·도보 조건을 확인해 주세요.")
        days.append(result)
    stage("validating")
    for day in days:
        problems = validate_day(c, day, *limits(c, date.fromisoformat(day["date"])))
        if problems:
            raise ValueError(" ".join(problems))
    return finish_generated_plan(c, days, origin, tools)


def generate_with_gemini(c, tools, candidates, origin, stage):
    catalog = {place.id: place for place in candidates}
    dates = [(c.start_date + timedelta(days=i)).isoformat()
             for i in range((c.end_date - c.start_date).days + 1)]
    failures = []
    visit_limit = PACE_VISITS.get(c.pace, 5)
    mix = ("6시간 이상인 날은 식사(food), 카페(cafe), 명소(sight)를 각각 한 곳 이상 포함하세요. "
           if c.visit_style == "mixed" else "산책과 관광 장소만 배치하세요. ")
    for attempt in range(3):
        stage("planning")
        response = tools.llm(
            '여행 조건에 맞는 실행 가능한 일정을 작성하세요. 제공된 장소 ID만 사용하세요. '
            f'모든 날짜를 포함하고 날짜별 최대 {visit_limit}개 방문을 배치하세요. '
            f'{mix}'
            '동선이 맞으면 무료 관람 장소나 공개 산책로를 일정에 포함하세요. '
            '제한 시간과 예산을 지킬 수 있으면 최대 방문 수에 가깝게 채우고, 관심사는 추가 방문의 우선순위로 사용하세요. '
            '시간과 이동 제한을 지키는 후보 중 public_mentions가 많은 장소를 우선하세요. '
            'null은 블로그 언급을 조회하지 않았다는 뜻입니다. '
            'JSON {"days":[{"date":"YYYY-MM-DD","items":[{"place_id":"ID","start":600,"duration":60}]}]} '
            '형식으로 답하세요. start는 자정부터 분, duration은 체류 분입니다. '
            '이동과 15분 휴식, 운영시간, 예산과 걷기 제한을 고려하세요. 검증 실패가 있으면 수정하세요.',
            {"conditions": c.model_dump(mode="json", exclude={"trip_departure"}), "places": [asdict(p) for p in candidates],
             "validation_errors": failures},
        )
        stage("validating")
        try:
            proposed = response["days"]
            if not isinstance(proposed, list) or [d["date"] for d in proposed] != dates:
                raise ValueError("여행 날짜를 모두 순서대로 포함해야 합니다.")
            days = []
            for index, proposed_day in enumerate(proposed):
                visits = proposed_day["items"]
                if not isinstance(visits, list) or not 1 <= len(visits) <= visit_limit:
                    raise ValueError(f"하루 방문 수는 1~{visit_limit}개여야 합니다.")
                day = {"date": dates[index], "items": [], "fixed_cost": fixed_cost(c, index)}
                position = origin
                seen = set()
                for visit in visits:
                    place = catalog.get(visit["place_id"])
                    if place is None or place.id in seen:
                        raise ValueError("조회된 서로 다른 장소 ID를 사용해야 합니다.")
                    start, duration = visit["start"], visit["duration"]
                    if type(start) is not int or type(duration) is not int or not 15 <= duration <= 240:
                        raise ValueError("방문 시간 형식을 확인하세요.")
                    item = make_item(place, position, 0, c, tools, day=day["date"], duration=duration)
                    if item is None:
                        raise ValueError(f"{place.name}의 운영시간에 방문을 배치할 수 없습니다.")
                    item.update(start=start, end=start + duration)
                    day["items"].append(item)
                    seen.add(place.id)
                    position = (place.lat, place.lon)
                problems = validate_day(c, day, *limits(c, date.fromisoformat(day["date"])))
                if problems:
                    raise ValueError(" ".join(problems))
                if lacks_full_day_mix(c, day):
                    raise ValueError("6시간 이상인 날에는 식사·카페·관광을 한 곳씩 배치하세요.")
                days.append(day)
            if c.budget_period == "trip" and sum(day["total"] for day in days) > budget_limit(c):
                raise ValueError("여행 전체 예산을 초과합니다. 예산 또는 포함 비용을 확인해 주세요.")
            for day in days:
                for item in day["items"]:
                    tools.verify(item["place"])
            plan = finish_generated_plan(c, days, origin, tools)
            plan["generator"] = "gemini"
            return plan
        except (KeyError, TypeError, ValueError) as error:
            failures = [str(error)]
    raise ValueError("Gemini 일정 검증에 실패했습니다. " + " ".join(failures))


def replace_course_visit(c, original, day_index, item_index, excluded_ids, tools):
    tools.destination = c.destination
    original_day = original["days"][day_index]
    items = original_day["items"]
    old = items[item_index]
    day_date = date.fromisoformat(original_day["date"])
    now = datetime.now(KOREA)
    earliest, latest = limits(c, day_date)
    if old.get("completed") or old.get("locked"):
        raise ValueError("방문을 완료했거나 고정한 장소는 교체할 수 없어요.")
    if day_date < now.date() or (day_date == now.date() and old["start"] < minute(now.time())):
        raise ValueError("이미 시작 시간이 지난 장소는 교체할 수 없어요.")

    place = old["place"]
    center = coords(place)
    excluded = set(excluded_ids) | {item["place"]["id"] for item in items}
    candidates = tools.opening_candidates((place["category"],), center, [day_date],
                                          indoor=place.get("indoor") is True, free=c.visit_style == "free_sights")
    options = sorted(
        (p for p in candidates if p.id not in excluded and p.category == place["category"]),
        key=lambda p: (p.category == "sight" and p.admission is None,
                       abs(p.lat - center[0]) + abs(p.lon - center[1])),
    )

    previous = items[item_index - 1] if item_index > 0 else None
    following = items[item_index + 1] if item_index + 1 < len(items) else None
    if options:
        origin = coords(previous["place"]) if previous else tools.resolve(c.accommodation)
        ready = previous["end"] + BUFFER if previous else earliest
        if day_date == now.date():
            ready = max(ready, minute(now.time()))
        for option in options[:8]:
            candidate = make_item(option, origin, ready, c, tools, item_id=old["id"], day=day_date.isoformat(),
                                  duration=old["end"] - old["start"], preferred_start=old["start"])
            if candidate is None:
                continue
            day = {**original_day, "items": list(items)}
            day.pop("route_orders_compared", None)
            day["items"][item_index] = candidate
            if following:
                next_route = tools.route(coords(candidate["place"]), coords(following["place"]), c.movement, c.walk_limit)
                if following.get("locked") or following.get("completed"):
                    previous_route = following["route"]
                    if (next_route.minutes > previous_route["minutes"] or next_route.walk > previous_route["walk"]
                            or next_route.price > previous_route["price"]
                            or (c.movement == "walk" and next_route.mode != "walk")):
                        continue
                else:
                    following_cost = (following["place"]["price"] * c.people
                                      + transport_cost(next_route.mode, next_route.price, c.people))
                    day["items"][item_index + 1] = {**following, "route": asdict(next_route), "cost": following_cost}
            if validate_day(c, day, earliest, latest):
                continue
            days = [dict(entry) for entry in original["days"]]
            days[day_index] = day
            try:
                plan = finish_plan(c, days)
            except ValueError:
                continue
            if candidate["place"]["source"] == "카카오 로컬":
                try:
                    tools.verify(candidate["place"])
                except ProviderError:
                    continue
            plan["days"] = [entry if index == day_index else original["days"][index]
                            for index, entry in enumerate(plan["days"])]
            changed = {candidate["id"]}
            if following and day["items"][item_index + 1] is not following:
                changed.add(following["id"])
            first = items[0]["route"]
            start = ((first["from_lat"], first["from_lon"]) if "from_lat" in first
                     else origin if item_index == 0 else tools.resolve(c.accommodation))
            describe_routes(day, tools, start, first.get("from_name", c.accommodation), c.walk_limit, changed)
            return {**original, **plan}, candidate
    raise ValueError("같은 종류에서 시간·이동·예산 조건에 맞는 다른 장소를 찾지 못했어요.")



def replan(c, original, request, tools):
    tools.destination = c.destination
    days = deepcopy(original["days"])
    day = next((day for day in days if day["date"] == request.day.isoformat()), None)
    if day is None:
        raise ValueError("여행 일정에 포함된 날짜를 선택해 주세요.")
    day.pop("route_orders_compared", None)
    earliest, latest = limits(c, request.day)
    now = datetime.now(KOREA)
    if request.day < now.date():
        raise ValueError("지난 날짜의 일정은 재계획할 수 없습니다.")
    cutoff = max(earliest, now.hour * 60 + now.minute) if request.day == now.date() else earliest
    rain = bool(re.search(r"(우천|비가|비 와|실내|야외.*(?:제외|빼))", request.request))
    intent = {"indoor": rain, "target": "", "delay": 0}
    delay = re.search(r"(\d{1,3})\s*분.*(?:지연|늦|미뤄|미루)", request.request)
    if delay:
        intent["delay"] = int(delay[1])
    try:
        extracted = tools.llm(
            "변경 의도를 JSON 객체로 반환하세요. indoor는 우천 또는 실내 요청의 boolean, "
            "target은 사용자가 교체를 요청한 기존 장소 이름 또는 빈 문자열, "
            "delay는 일정 지연 요청의 분 단위 정수 또는 0입니다.",
            {"request": request.request, "places": [i["place"]["name"] for i in day["items"]]}, fast_reply=True,
        )
        if extracted:
            if isinstance(extracted.get("indoor"), bool):
                intent["indoor"] = rain or extracted["indoor"]
            if isinstance(extracted.get("target"), str):
                intent["target"] = extracted["target"][:150]
            if type(extracted.get("delay")) is int and 0 <= extracted["delay"] <= 180:
                intent["delay"] = extracted["delay"]
    except ProviderError:
        pass

    point = request.starting_point
    origin = (point.lat, point.lon) if point else tools.resolve(request.starting_place or c.accommodation)
    position = origin
    ready = cutoff + intent["delay"]
    started = False
    origin_name = "현재 위치" if point else request.starting_place or c.accommodation
    changed = False
    used = {item["place"]["id"] for item in day["items"]}
    candidates = None
    for index, old in enumerate(day["items"]):
        place = old["place"]
        past = old["completed"] or old["start"] < cutoff
        if past or old["locked"]:
            if not past:
                incoming = tools.route(position, coords(place), c.movement, c.walk_limit)
                # Keep fixed entries byte-for-byte and verify the new gap as well.
                if ready + max(incoming.minutes, old["route"]["minutes"]) > old["start"]:
                    raise ValueError("고정 방문에 제시간에 도착할 수 없습니다. 출발 지점이나 변경 조건을 조정해 주세요.")
                prior_route = old["route"]
                if incoming.walk > prior_route["walk"] or incoming.price > prior_route["price"]:
                    raise ValueError("고정 방문으로 가는 새 경로의 도보 시간 또는 비용이 늘어납니다. 다른 출발 지점을 입력해 주세요.")
            if started or not past:
                position, ready = coords(place), old["end"] + BUFFER
                origin_name = place["name"]
                started = True
            elif old["end"] > cutoff and not request.starting_place and not point:
                position, ready = coords(place), old["end"] + BUFFER + intent["delay"]
                origin_name = place["name"]
                started = True
            continue
        replace = (intent["indoor"] and place["indoor"] is not True) or (
            bool(intent["target"]) and intent["target"] in place["name"]
        ) or place["name"] in request.request and bool(re.search(r"(바꿔|빼|대체)", request.request))
        if replace:
            if candidates is None:
                categories = c.interests if c.visit_style == "mixed" else ("sight",)
                candidates = tools.opening_candidates(categories, origin, [request.day], indoor=intent["indoor"],
                                                      free=c.visit_style == "free_sights")
            options = sorted((p for p in candidates if p.category == place["category"] and p.id not in used),
                             key=lambda p: abs(p.lat - position[0]) + abs(p.lon - position[1]))
            if not options:
                raise ValueError(f"{place['name']}의 대체 장소를 찾지 못했습니다.")
            next_locked = next((i for i in day["items"][index + 1:] if i["locked"]), None)
            for candidate in options[:4]:
                new = make_item(candidate, position, max(ready, old["start"] - old["route"]["minutes"]), c, tools,
                                day=request.day.isoformat())
                if new is not None and new["end"] <= latest and (
                    next_locked is None or new["end"] + BUFFER + next_locked["route"]["minutes"] <= next_locked["start"]
                ):
                    used.add(candidate.id)
                    break
            else:
                raise ValueError(f"{place['name']} 대신 방문할 수 있는 시간대가 없습니다.")
        else:
            route = tools.route(position, coords(place), c.movement, c.walk_limit)
            length = old["end"] - old["start"]
            earliest_visit = max(old["start"], ready + route.minutes)
            windows = visit_windows(place.get("hours_by_date"), place.get("hours"), day["date"])
            start = next_open_start(earliest_visit, length, windows)
            if start is None:
                raise ValueError(f"{place['name']}을 운영시간 안에 다시 배치할 수 없어요.")
            new = {**old, "start": start, "end": start + length, "route": asdict(route),
                   "cost": place["price"] * c.people + transport_cost(route.mode, route.price, c.people)}
        if new != old:
            new["route"].update(from_name=origin_name, from_lat=position[0], from_lon=position[1])
            if new["route"].get("bus_minutes") is None and position != coords(new["place"]):
                transit = tools.transit_route(position, coords(new["place"]), c.walk_limit)
                if transit and transit.bus_minutes is not None:
                    new["route"]["bus_minutes"] = transit.bus_minutes
            changed = True
            day["items"][index] = new
        origin_name = new["place"]["name"]
        position, ready, started = coords(new["place"]), new["end"] + BUFFER, True
    if not changed:
        raise ValueError("변경 가능한 항목이 없습니다. 남은 장소 이름과 변경 내용 또는 지연 시간을 입력해 주세요.")
    problems = validate_day(c, day, earliest, latest)
    if problems:
        raise ValueError(" ".join(problems) + " 출발지나 요청을 조정해 주세요.")
    reason = "우천·실내 조건 반영" if intent["indoor"] else "사용자 요청 반영"
    plan = finish_plan(c, days)
    for field in ("generation_source", "lodging", "luggage_storage",
                  "trip_departure", "intercity_drive_km", "intercity_fuel_cost"):
        if field in original:
            plan[field] = original[field]
    return plan, f"{reason} · {request.request}"[:500]
