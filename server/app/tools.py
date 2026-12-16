from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from html import unescape
import logging
from math import ceil, cos, hypot, radians
from os import getenv
import re
from threading import Lock
from time import monotonic, sleep
from typing import Literal

import httpx

from .db import timestamp
from .opening_hours import OFFICIAL_HOURS, rule_windows
from .schemas import Category, Point


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    category: Category | Literal["lodging"]
    lat: float
    lon: float
    indoor: bool | None
    hours: tuple[int, int] | None
    price: int
    source: str = "부산 시연 데이터"
    fetched_at: str | None = None
    url: str | None = None
    locality: str = ""
    public_mentions: int | None = None
    popularity_checked_at: str | None = None
    address: str | None = None
    admission: str | None = None
    admission_url: str | None = None
    hours_by_date: dict[str, tuple[tuple[int, int], ...]] | None = None
    hours_source: str | None = None
    hours_url: str | None = None
    hours_checked_at: str | None = None


@dataclass(frozen=True)
class Route:
    minutes: int
    walk: int
    price: int
    mode: str
    source: str
    distance_m: int | None = None
    bus_minutes: int | None = None


# Fictional venues in three clusters. Their hours and prices are scenario inputs.
CATALOG = [
    Place("hae-food-1", "해변 국밥집", "food", 35.1604, 129.1615, True, (540, 1260), 11000),
    Place("hae-food-2", "달맞이 비빔밥", "food", 35.1622, 129.1620, True, (660, 1260), 14000),
    Place("hae-cafe-1", "해운대 파도 카페", "cafe", 35.1615, 129.1613, True, (600, 1200), 6500),
    Place("hae-cafe-2", "해변 골목 커피", "cafe", 35.1596, 129.1616, True, None, 5500),
    Place("hae-sight-1", "해운대 해변 산책 구간", "sight", 35.1587, 129.1605, False, (0, 1440), 0, admission="demo_free"),
    Place("hae-sight-2", "해운대 실내 전시관", "sight", 35.1591, 129.1602, True, (600, 1140), 12000),
    Place("nam-food-1", "남포 시장 식당", "food", 35.0986, 129.0299, True, (600, 1200), 11000),
    Place("nam-cafe-1", "남포 골목 카페", "cafe", 35.0994, 129.0315, True, (630, 1200), 6500),
    Place("nam-sight-1", "남포 광장 산책 구간", "sight", 35.0989, 129.0291, False, (0, 1440), 0, admission="demo_free"),
    Place("nam-sight-2", "남포 실내 전시관", "sight", 35.0997, 129.0305, True, (600, 1140), 7000),
    Place("seo-food-1", "서면 골목 식당", "food", 35.1568, 129.0595, True, (600, 1260), 12500),
    Place("seo-cafe-1", "서면 커피바", "cafe", 35.1570, 129.0605, True, (600, 1200), 6000),
    Place("seo-sight-1", "서면 거리 산책 구간", "sight", 35.1562, 129.0607, False, (0, 1440), 0, admission="demo_free"),
    Place("seo-sight-2", "서면 실내 체험관", "sight", 35.1566, 129.0599, True, (600, 1140), 9000),
]
ANCHORS = {
    "해운대": (35.1631, 129.1589),
    "남포": (35.0979, 129.0344),
    "서면": (35.1579, 129.0592),
    "부산역": (35.1152, 129.0415),
    "광안리": (35.1533, 129.1186),
    "광안역": (35.1579, 129.1132),
}
QUERIES = {"food": ("맛집", "FD6", 13000), "cafe": ("카페", "CE7", 7000),
           "sight": ("관광명소", "AT4", 12000), "lodging": ("숙소", "AD5", 0)}
MAX_CALLS = 60
MAX_ROUTE_LOOKUPS = 20
POPULARITY_CANDIDATES_PER_CATEGORY = 4
BLOG_SAMPLE_SIZE = 20
BLOG_LOOKBACK_DAYS = 180
overpass_cache = {}
_osrm_lock = Lock()
_osrm_next_request = 0.0


def search_text(value):
    return re.sub(r"[^\w]", "", unescape(re.sub(r"<[^>]*>", "", str(value)))).casefold()


# Free admission applies to these named sites, matched within their municipality.
FREE_SIGHT_SOURCES = {
    "부산": {
        "동백공원": "https://www.visitbusan.net/index.do?menuCd=DOM_000000201001001000&uc_seq=284",
        "동백섬": "https://www.visitbusan.net/index.do?menuCd=DOM_000000201001001000&uc_seq=284",
    },
    "서울": {
        "청계천": "https://korean.visitseoul.net/nature/청계천/KOP000034",
        "청계광장": "https://korean.visitseoul.net/nature/청계천/KOP000034",
        "서울숲곤충식물원": "https://korean.visitkorea.or.kr/detail/ms_detail.do?cotid=155fec0a-e37e-43cf-b1e6-cbb25200a19d",
    },
    "경주": {
        "월정교": "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=dc36ca8b-a6df-49d0-a15b-73a8fd242774",
        "경주계림": "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=d1862e5a-f502-4272-ae4c-e44fa2d0f224",
        "보문정": "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=470a9824-b101-439e-a30a-2e683df3fca4",
    },
}
OPEN_WALK = re.compile(r"(?:산책로|둘레길|데크길|하천길|해수욕장|수변공원|근린공원|시민공원)(?:\d+코스)?$")
FEE_RISK = re.compile(r"유료|매표|주차장|수목원|테마파크|케이블카|리조트|야영|캠핑|오토캠핑|유원지|출렁다리")


def sight_admission(name, address):
    normalized = re.sub(r"\s+", "", name)
    for city, sources in FREE_SIGHT_SOURCES.items():
        if any(token.startswith(city) for token in address.split()[:3]) and normalized in sources:
            return "verified_free", sources[normalized]
    if OPEN_WALK.search(normalized) and not FEE_RISK.search(normalized):
        return "public_walk", None
    return None, None


class ProviderError(ValueError):
    pass


# Planning assumptions for one gasoline car. No live fuel price is implied.
FUEL_PRICE_PER_LITER = 1700
FUEL_KM_PER_LITER = 12


def route_coordinates(raw):
    if not isinstance(raw, list) or len(raw) < 2:
        return []
    points = []
    for pair in raw:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            return []
        try:
            lon, lat = map(float, pair[:2])
        except (TypeError, ValueError, OverflowError):
            return []
        if not (33 <= lat <= 39 and 124 <= lon <= 132):
            return []
        if not points or points[-1] != [lat, lon]:
            points.append([lat, lon])
    return points if len(points) >= 2 else []


def fuel_cost(meters):
    return ceil(meters * FUEL_PRICE_PER_LITER / (1000 * FUEL_KM_PER_LITER))


class Tools:
    def __init__(self, destination='부산'):
        self.destination = destination
        self.calls = 0
        self.cache = {}
        self.route_lookups = 0
        self.blog_available = True

    def call(self, method, url, *, attempts=2, diagnostic=None, retry_backoff=0, **kwargs):
        for attempt in range(attempts):
            if self.calls >= MAX_CALLS:
                raise ProviderError("외부 도구 호출 한도에 도달했습니다.")
            self.calls += 1
            try:
                with httpx.Client(timeout=httpx.Timeout(60, connect=5)) as client:
                    response = client.request(method, url, **kwargs)
                if response.status_code >= 500 and attempt + 1 < attempts:
                    if diagnostic:
                        logging.getLogger("uvicorn.error").warning(
                            "%s returned HTTP %d, retrying", diagnostic, response.status_code,
                        )
                    if retry_backoff:
                        sleep(retry_backoff * (attempt + 1))
                    continue
                response.raise_for_status()
                data = response.json()
                if isinstance(data, dict):
                    return data
                break
            except (httpx.TimeoutException, httpx.NetworkError) as error:
                if diagnostic:
                    logging.getLogger("uvicorn.error").warning("%s unavailable: %s", diagnostic, type(error).__name__)
                continue
            except httpx.HTTPStatusError as error:
                if diagnostic:
                    logging.getLogger("uvicorn.error").warning("%s returned HTTP %d", diagnostic, error.response.status_code)
                break
            except (httpx.HTTPError, ValueError) as error:
                if diagnostic:
                    logging.getLogger("uvicorn.error").warning("%s response failed: %s", diagnostic, type(error).__name__)
                break
        raise ProviderError("외부 도구 응답을 확인할 수 없습니다.")

    def kakao(self, query, **params):
        result = self.call(
            "GET", "https://dapi.kakao.com/v2/local/search/keyword.json",
            headers={"Authorization": f"KakaoAK {getenv('KAKAO_REST_API_KEY')}"},
            params={"query": query, "size": 12, **params},
        )
        if not isinstance(result.get("documents"), list):
            raise ProviderError("카카오 장소 응답 형식이 올바르지 않습니다.")
        return result["documents"]

    def luggage_storage(self, origin):
        if not getenv("KAKAO_REST_API_KEY"):
            return None
        for query in ("물품보관함", "짐보관"):
            for row in self.kakao(query, x=origin[1], y=origin[0], radius=3000, sort="distance"):
                name = row.get("place_name", "")
                if row.get("address_name") and any(word in name.replace(" ", "") for word in (
                    "물품보관", "짐보관", "캐리어보관", "코인락커", "코인로커",
                )):
                    place_id = str(row.get("id", ""))
                    return {"name": name, "address": row.get("road_address_name") or row["address_name"],
                            "url": f"https://place.map.kakao.com/{place_id}" if place_id.isdigit() else None,
                            "source": "카카오 로컬"}
        return None

    def candidates(self, interests, area, *, indoor=False, popularity=False, free=False):
        if not getenv("KAKAO_REST_API_KEY"):
            if self.destination != "부산" or getenv("GEMINI_API_KEY"):
                raise ProviderError("전국 장소 검색에는 KAKAO_REST_API_KEY 설정이 필요합니다.")
            return [p for p in CATALOG if p.category in interests and (not indoor or p.indoor)
                    and (not free or p.admission == "demo_free")]
        found = {}
        for category in dict.fromkeys(interests):
            label, code, estimate = QUERIES[category]
            if indoor and category == "sight":
                label, code = "박물관", ""
            kwargs = {"category_group_code": code} if code else {}
            if area:
                kwargs.update(x=area[1], y=area[0], radius=20000 if popularity else 5000,
                              sort="accuracy" if popularity else "distance")
            search_terms = [label]
            if free and category == "sight":
                known_names = list(FREE_SIGHT_SOURCES.get(self.destination, {}))
                search_terms = known_names + (["산책로", "수변공원", "해수욕장"] if not indoor else ["무료 박물관"])
                kwargs.pop("category_group_code", None)
            rows = {}
            if category == "sight" and not free and not indoor:
                search_terms.append("산책로")
            for term in search_terms:
                query_options = kwargs.copy()
                if term == "산책로":
                    query_options.pop("category_group_code", None)
                try:
                    results = self.kakao(f"{self.destination} {term}", **query_options)
                except ProviderError:
                    if term == "산책로" and not free:
                        continue
                    raise
                for row in results:
                    if isinstance(row, dict) and row.get("id"):
                        rows.setdefault(str(row["id"]), row)
            for row in rows.values():
                if not isinstance(row, dict) or not row.get("address_name"):
                    continue
                try:
                    point = Point(lat=row["y"], lon=row["x"])
                    place_id, name = str(row["id"]), str(row["place_name"])
                    if not place_id or not name:
                        continue
                except (KeyError, ValueError, TypeError):
                    continue
                indoor_flag = True if category != "sight" or indoor else None
                url = f"https://place.map.kakao.com/{place_id}" if place_id.isdigit() else None
                location = str(row["address_name"])
                locality = " ".join(location.split()[:2])
                admission, admission_url = sight_admission(name, location) if category == "sight" else (None, None)
                if free and admission is None:
                    continue
                if admission_url and any(place.admission_url == admission_url for place in found.values()):
                    continue
                if admission == "public_walk":
                    indoor_flag = False
                if indoor and admission is not None and re.sub(r"\s+", "", name) != "서울숲곤충식물원":
                    continue
                found[place_id] = Place(place_id, name, category, point.lat, point.lon, indoor_flag,
                                        None, 0 if admission else estimate, "카카오 로컬", timestamp(), url, locality,
                                        address=str(row.get("road_address_name") or location).strip(),
                                        admission=admission, admission_url=admission_url)
        if free:
            return sorted(found.values(), key=lambda place: place.admission != "verified_free")
        if popularity:
            shortlisted = []
            for category in dict.fromkeys(interests):
                group = [place for place in found.values() if place.category == category]
                scored = [self.with_public_mentions(place) for place in group[:POPULARITY_CANDIDATES_PER_CATEGORY]]
                shortlisted.extend(sorted(scored, key=lambda place: -(place.public_mentions or 0)))
                shortlisted.extend(group[POPULARITY_CANDIDATES_PER_CATEGORY:POPULARITY_CANDIDATES_PER_CATEGORY + 2])
                if category == "sight":
                    kept = {place.id for place in shortlisted}
                    shortlist_walks = [place for place in group if place.admission and place.id not in kept]
                    shortlisted.extend(shortlist_walks[:3])
            return shortlisted
        return list(found.values())

    def opening_candidates(self, interests, area, dates, *, indoor=False, popularity=False, free=False):
        places = self.candidates(interests, area, indoor=indoor, popularity=popularity, free=free)
        if not getenv("KAKAO_REST_API_KEY"):
            return places

        candidates = {place.id: place for place in places}
        published = [entry for entry in OFFICIAL_HOURS if entry.city in self.destination
                     and entry.category in interests and (not indoor or entry.indoor) and (not free or entry.free)]
        for entry in published:
            names = {search_text(name) for name in entry.names}
            address = search_text(entry.area)
            place = next((place for place in places if search_text(place.name) in names and
                          address in search_text(place.address or "") and address), None)
            if place is None:
                try:
                    rows = self.kakao(f"{entry.city} {entry.names[0]}", x=area[1], y=area[0], radius=20000)
                except ProviderError:
                    continue
                for row in rows:
                    try:
                        primary_address = row.get("road_address_name") or row["address_name"]
                        addresses = row["address_name"] + " " + primary_address
                        if search_text(row["place_name"]) not in names or address not in search_text(addresses):
                            continue
                        place_id = str(row["id"])
                        point = Point(lat=row["y"], lon=row["x"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    place = Place(place_id, row["place_name"], entry.category, point.lat, point.lon,
                                  entry.indoor, None, 0 if entry.free else QUERIES[entry.category][2],
                                  "카카오 로컬", timestamp(), f"https://place.map.kakao.com/{place_id}",
                                  address=primary_address)
                    break
            if place is not None:
                place = replace(place, indoor=entry.indoor)
                if entry.free:
                    place = replace(place, admission="verified_free", admission_url=entry.url, price=0)
                candidates[place.id] = self.with_opening_rule(place, entry.rule, dates, "공식 관광 안내", entry.url)

        if not all(sum(place.category == kind and bool(place.hours or place.hours_by_date)
                       for place in candidates.values()) >= 2 for kind in interests):
            for osm in self.osm_opening_places(area, interests, indoor=indoor, free=free):
                name = search_text(osm.name)
                nearby = next((place for place in candidates.values() if
                               search_text(place.name) == name and abs(place.lat - osm.lat) < .001 and
                               abs(place.lon - osm.lon) < .001), None)
                if osm.id in candidates or (nearby and (nearby.hours or nearby.hours_by_date)):
                    continue
                raw, url = osm.hours_source, osm.hours_url
                place = nearby or osm
                candidates[place.id] = self.with_opening_rule(place, raw, dates, "© OpenStreetMap contributors", url)
        return list(candidates.values())

    @staticmethod
    def with_opening_rule(place, rule, dates, source, url):
        windows = {day.isoformat(): value for day in dates if (value := rule_windows(rule, day)) is not None}
        return replace(place, hours=None, hours_by_date=windows, hours_source=source, hours_url=url,
                       hours_checked_at=timestamp() if source.startswith("©") else None)

    def osm_opening_places(self, area, interests, *, indoor=False, free=False):
        endpoint = getenv("OSM_OVERPASS_URL", "https://overpass-api.de/api/interpreter")
        if not endpoint or area is None:
            return []
        lat, lon = map(lambda value: round(value, 2), area)
        key = (endpoint, lat, lon)
        cached = overpass_cache.get(key)
        if cached and monotonic() - cached[0] < 900:
            elements = cached[1]
        else:
            bbox = f"{lat - .035:.3f},{lon - .045:.3f},{lat + .035:.3f},{lon + .045:.3f}"
            expression = (
                f'[out:json][timeout:5];(nwr({bbox})["opening_hours"]["name"]'
                '["amenity"~"^(restaurant|fast_food|cafe|arts_centre)$"];'
                f'nwr({bbox})["opening_hours"]["name"]["tourism"~"^(museum|gallery|attraction|viewpoint)$"];'
                f'nwr({bbox})["opening_hours"]["name"]["leisure"="park"];);out center 240;'
            )
            try:
                result = self.call("POST", endpoint, attempts=1, timeout=httpx.Timeout(7, connect=3),
                                   data={"data": expression})
                elements = result.get("elements")
                if not isinstance(elements, list):
                    elements = []
            except ProviderError:
                elements = []
            if len(overpass_cache) >= 64:
                overpass_cache.clear()
            overpass_cache[key] = (monotonic(), elements)
        places = []
        for element in elements:
            try:
                tags = element["tags"]
                amenity, tourism = tags.get("amenity"), tags.get("tourism")
                category = "cafe" if amenity == "cafe" else "food" if amenity in ("restaurant", "fast_food") else "sight"
                enclosed = category != "sight" or tourism in ("museum", "gallery") or amenity == "arts_centre"
                is_free = tags.get("fee") == "no"
                if (category not in interests or (indoor and not enclosed) or (free and not is_free)
                        or tags.get("access") in ("no", "private", "customers") and category == "sight"):
                    continue
                point = element.get("center", element)
                coords = Point(lat=point["lat"], lon=point["lon"])
                kind, osm_id = element["type"], int(element["id"])
                rule, name = tags["opening_hours"], tags.get("name:ko", tags["name"])
                if kind not in ("node", "way", "relation") or not isinstance(rule, str):
                    continue
            except (KeyError, TypeError, ValueError):
                continue
            url = f"https://www.openstreetmap.org/{kind}/{osm_id}"
            places.append(Place(f"osm-{kind}-{osm_id}", name, category, coords.lat, coords.lon, enclosed,
                                None, 0 if category == "sight" and is_free else QUERIES[category][2],
                                "OpenStreetMap", timestamp(), url, admission="public_walk" if is_free else None,
                                hours_source=rule, hours_url=url))
        return places

    def with_public_mentions(self, place):
        if not self.blog_available:
            return place
        try:
            result = self.call(
                "GET", "https://dapi.kakao.com/v2/search/blog", attempts=1,
                timeout=httpx.Timeout(4, connect=2),
                headers={"Authorization": f"KakaoAK {getenv('KAKAO_REST_API_KEY')}"},
                params={"query": f"{place.locality or self.destination} {place.name}",
                        "size": BLOG_SAMPLE_SIZE, "sort": "accuracy"},
            )
        except ProviderError:
            self.blog_available = False
            return place
        documents = result.get("documents")
        if not isinstance(documents, list):
            self.blog_available = False
            return place
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=BLOG_LOOKBACK_DAYS)
        name = search_text(place.name)
        blogs = set()
        for document in documents[:BLOG_SAMPLE_SIZE]:
            try:
                posted = datetime.fromisoformat(document["datetime"])
                blog = search_text(document.get("blogname", ""))
                body = search_text(document["title"]) + " " + search_text(document["contents"])
                if name and blog and cutoff <= posted <= now and name in body:
                    blogs.add(blog)
            except (KeyError, TypeError, ValueError):
                continue
        return replace(place, public_mentions=len(blogs), popularity_checked_at=now.isoformat())

    def resolve(self, label, *, nationwide=False):
        if (nationwide or self.destination == "부산") and label in ANCHORS:
            return ANCHORS[label]
        for p in CATALOG:
            if self.destination == "부산" and p.name == label:
                return p.lat, p.lon
        if getenv("KAKAO_REST_API_KEY"):
            query = label if nationwide or label == self.destination else f"{self.destination} {label}"
            rows = self.kakao(query)
            if nationwide:
                normalized = search_text(label)
                rows = sorted(rows, key=lambda row: search_text(row.get("place_name", "")) != normalized)
            for row in rows:
                try:
                    if not row["address_name"]:
                        continue
                    point = Point(lat=row["y"], lon=row["x"])
                    return point.lat, point.lon
                except (KeyError, ValueError, TypeError):
                    continue
        for name, coords in ANCHORS.items():
            if self.destination == "부산" and name in label:
                return coords
        raise ProviderError("출발 위치를 찾지 못했습니다. 해운대, 남포, 서면, 부산역 등으로 입력해 주세요.")

    def verify(self, place):
        if place["source"] == "OpenStreetMap" and place.get("hours_by_date"):
            return
        if place["source"] != "카카오 로컬":
            raise ProviderError("실제 조회된 장소만 Gemini 일정에 사용할 수 있습니다.")
        rows = self.kakao(place["name"], x=place["lon"], y=place["lat"], radius=500)
        for row in rows:
            try:
                matched = str(row["id"]) == place["id"] and (
                    abs(float(row["y"]) - place["lat"]) < .005
                    and abs(float(row["x"]) - place["lon"]) < .005)
            except (KeyError, TypeError, ValueError):
                continue
            if matched:
                place["verification"] = "카카오 장소명 재검색·ID·좌표 일치"
                place["verified_at"] = timestamp()
                return
        raise ProviderError("장소 재확인 실패 · " + place["name"])

    def route_lookup(self, method, url, **kwargs):
        if self.route_lookups >= MAX_ROUTE_LOOKUPS:
            return {}
        self.route_lookups += 1
        try:
            return self.call(method, url, attempts=1, timeout=httpx.Timeout(4, connect=2), **kwargs)
        except ProviderError:
            return {}

    def map_route(self, origin, destination, mode):
        if origin == destination:
            return {"status": "same_location", "paths": []}
        if mode in ("walk", "transit") and getenv("KAKAO_REST_API_KEY"):
            route = self.kakao_map_route(origin, destination, mode)
            if route:
                return route
        if mode in ("walk", "car"):
            route = self.osrm_map_route(origin, destination, "foot" if mode == "walk" else "car")
            if route:
                return route
        return {"status": "unavailable", "paths": []}

    def kakao_map_route(self, origin, destination, mode):
        key = getenv("KAKAO_REST_API_KEY")
        if not key:
            return None
        resource = "walk" if mode == "walk" else "publictraffic"
        result = self.route_lookup(
            "GET", f"https://dapi.kakao.com/v2/routing/{resource}",
            headers={"Authorization": f"KakaoAK {key}"},
            params={"start_x": origin[1], "start_y": origin[0],
                    "end_x": destination[1], "end_y": destination[0]},
        )
        if result.get("status") != "OK":
            return None
        try:
            if mode == "walk":
                steps = [step for leg in result["route"]["legs"] for step in leg["steps"]]
            else:
                steps = result["routes"][0]["steps"]
            paths = [route_coordinates((step.get("path") or {}).get("points")) for step in steps]
            partial = any(not path and (step.get("properties") or {}).get("distance", 0)
                          for step, path in zip(steps, paths))
        except (KeyError, IndexError, TypeError, AttributeError, ValueError):
            return None
        available = [path for path in paths if path]
        if available:
            return {"status": "partial" if partial else "ok", "paths": available, "source": "카카오맵"}
        return None

    def osrm_map_route(self, origin, destination, profile):
        global _osrm_next_request
        base = getenv("TRIPMATE_OSRM_URL", "https://routing.openstreetmap.de").rstrip("/")
        if not base:
            return None
        if base == "https://routing.openstreetmap.de":
            with _osrm_lock:
                sleep(max(0, _osrm_next_request - monotonic()))
                _osrm_next_request = monotonic() + 1.0
        start_lat, start_lon = origin
        end_lat, end_lon = destination
        coordinates = f"{start_lon:.6f},{start_lat:.6f};{end_lon:.6f},{end_lat:.6f}"
        result = self.route_lookup(
            "GET", f"{base}/routed-{profile}/route/v1/driving/{coordinates}",
            headers={"User-Agent": "TripMate/0.1 (itinerary map)"},
            params={"overview": "full", "geometries": "geojson", "radiuses": "100;100", "alternatives": "false"},
        )
        if result.get("code") != "Ok":
            return None
        try:
            geometry = result["routes"][0]["geometry"]
            if geometry["type"] != "LineString":
                return None
            path = route_coordinates(geometry["coordinates"])
        except (KeyError, IndexError, TypeError):
            return None
        return {"status": "ok", "paths": [path], "source": "OSRM · OpenStreetMap"} if path else None

    def pedestrian_route(self, origin, destination):
        if not (key := getenv("TMAP_APP_KEY")):
            return None
        result = self.route_lookup(
            "POST", "https://apis.openapi.sk.com/tmap/routes/pedestrian",
            headers={"appKey": key}, params={"version": 1},
            json={"startX": origin[1], "startY": origin[0],
                  "endX": destination[1], "endY": destination[0],
                  "startName": "Start", "endName": "End", "searchOption": "10",
                  "reqCoordType": "WGS84GEO", "resCoordType": "WGS84GEO"},
        )
        for feature in result.get("features") or []:
            try:
                info = feature["properties"]
                meters = ceil(float(info["totalDistance"]))
                minutes = ceil(float(info["totalTime"]) / 60)
                if meters > 0 and minutes > 0:
                    return Route(minutes, minutes, 0, "walk", "TMAP 보행자 경로", meters)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        return None

    def transit_route(self, origin, destination, limit):
        if not (key := getenv("ODSAY_API_KEY")):
            return None
        result = self.route_lookup(
            "GET", "https://api.odsay.com/v1/api/searchPubTransPathT",
            params={"apiKey": key, "SX": origin[1], "SY": origin[0],
                    "EX": destination[1], "EY": destination[0], "lang": 0, "SearchType": 0},
        )
        data = result.get("result")
        if not isinstance(data, dict):
            return None
        options = []
        for path in data.get("path") or []:
            try:
                info = path["info"]
                walked = sum(int(segment["sectionTime"]) for segment in path["subPath"]
                             if segment["trafficType"] == 3)
                total = int(info["totalTime"])
                price = int(info["payment"])
                meters = ceil(float(info["totalDistance"]))
                if 0 <= walked <= total and total > 0 and price >= 0 and meters > 0:
                    uses_bus = any(segment["trafficType"] == 2 for segment in path["subPath"])
                    options.append(Route(total, walked, price, "transit", "ODsay 대중교통 경로", meters,
                                         total if uses_bus else None))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        selected = min(options, key=lambda r: (r.walk > limit, r.distance_m, r.minutes, r.walk), default=None)
        if selected:
            bus = min((r.bus_minutes for r in options if r.bus_minutes is not None), default=None)
            return replace(selected, bus_minutes=bus)
        return None

    def route(self, origin, destination, movement, limit):
        if origin == destination:
            return Route(0, 0, 0, movement, "같은 위치", 0)
        key = (origin, destination, movement, limit)
        if key in self.cache:
            return self.cache[key]
        lat, lon = origin
        to_lat, to_lon = destination
        distance = hypot((to_lat - lat) * 111, (to_lon - lon) * 111 * cos(radians(lat)))
        meters = max(1, ceil(distance * 1300))
        walk = max(1, ceil(meters * 60 / 4200))
        if movement == "car":
            selected = Route(max(1, ceil(meters * 60 / 25000)), 0, fuel_cost(meters),
                             "car", "좌표 기반 자가용 추정", meters)
            self.cache[key] = selected
            return selected
        walking = Route(walk, walk, 0, "walk", "좌표 기반 도보 추정", meters)
        if movement == "walk" or walk <= min(12, limit):
            walking = self.pedestrian_route(origin, destination) or walking
        if movement == "walk" or walking.walk <= min(12, limit):
            selected = walking
        else:
            selected = self.transit_route(origin, destination, limit) or Route(
                12 + ceil(distance * 3.5), 8, 1700, "transit", "좌표 기반 대중교통 추정", meters)
        self.cache[key] = selected
        return selected

    def llm(self, instruction, payload, *, fast_reply=False):
        import json
        import re
        key = getenv("GEMINI_API_KEY")
        if not key:
            return None
        model = getenv("GEMINI_MODEL", "gemini-2.5-flash")
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", model):
            raise ProviderError("GEMINI_MODEL 설정을 확인해 주세요.")
        request_limits = {
            "attempts": 3, "timeout": httpx.Timeout(15, connect=5),
            "diagnostic": "Gemini chat", "retry_backoff": 1,
        } if fast_reply else {}
        result = self.call(
            "POST", f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            **request_limits,
            headers={"x-goog-api-key": key},
            json={"systemInstruction": {"parts": [{"text": instruction}]},
                  "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
                  "generationConfig": {"responseMimeType": "application/json"}},
        )
        try:
            parts = result["candidates"][0]["content"]["parts"]
            data = json.loads("".join(p.get("text", "") for p in parts))
            if isinstance(data, dict):
                return data
        except (KeyError, IndexError, TypeError, ValueError):
            pass
        if fast_reply:
            candidates = result.get("candidates")
            candidate = candidates[0] if isinstance(candidates, list) and candidates else None
            finish = candidate.get("finishReason") if isinstance(candidate, dict) else None
            known_reasons = {"STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "LANGUAGE", "OTHER"}
            logging.getLogger("uvicorn.error").warning(
                "Gemini chat could not read structured reply (finish=%s)",
                finish if isinstance(finish, str) and finish in known_reasons else "unavailable",
            )
        raise ProviderError("Gemini 구조화 응답을 읽을 수 없습니다.")


weather_cache: dict[tuple[str, float, float], tuple[float, dict]] = {}


def weather(day, latitude=35.18, longitude=129.08):
    if getenv("WEATHER_PROVIDER", "open_meteo") == "demo":
        return {"status": "ok", "rain": True, "weather_code": 61, "source": "우천 시연 데이터", "fetched_at": None}
    key = (day.isoformat(), latitude, longitude)
    cached = weather_cache.get(key)
    if cached and monotonic() - cached[0] < 600:
        return cached[1]
    try:
        data = Tools().call("GET", "https://api.open-meteo.com/v1/forecast", attempts=1,
                            timeout=httpx.Timeout(6, connect=3),
                            params={"latitude": latitude, "longitude": longitude,
                                    "daily": "weather_code,temperature_2m_min,temperature_2m_max,"
                                             "precipitation_sum,precipitation_probability_max",
                                    "timezone": "Asia/Seoul", "forecast_days": 16})
        daily = data["daily"]
        index = daily["time"].index(day.isoformat())
        values = {key: daily[key][index] for key in (
            "weather_code", "temperature_2m_min", "temperature_2m_max",
            "precipitation_sum", "precipitation_probability_max",
        )}
        rain_mm = values["precipitation_sum"]
        chance = values["precipitation_probability_max"]
        rain = None if rain_mm is None and chance is None else (rain_mm or 0) >= 0.1 or (chance or 0) > 0
        result = {"status": "ok", "rain": rain, "rain_mm": rain_mm, **values,
                  "source": "Open-Meteo", "fetched_at": timestamp()}
        if len(weather_cache) >= 32:
            weather_cache.clear()
        weather_cache[key] = (monotonic(), result)
        return result
    except (ValueError, KeyError, TypeError, IndexError):
        if cached:
            return {**cached[1], "status": "stale"}
        return {"status": "unavailable", "rain": None, "source": "Open-Meteo", "fetched_at": None}
