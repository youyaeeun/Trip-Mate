from datetime import date, datetime, timedelta
import re

from pydantic import ValidationError

from .planner import KOREA, QUESTIONS, extract_requirements
from .schemas import Conditions, TravelPreferences
from .tools import ANCHORS


DESTINATIONS = (
    "서울", "부산", "제주", "강릉", "경주", "여수", "전주", "속초", "인천", "대전", "광주", "대구",
    "울산", "세종", "수원", "춘천", "양양", "통영", "거제", "포항", "목포", "순천", "안동", "청주",
    "공주", "군산", "단양", "가평", "양평", "평창", "삼척", "남해", "담양", "보성", "성남", "천안",
)
DESTINATION = re.compile(r"(?<![가-힣])(" + "|".join(DESTINATIONS)
                         + r")(?:특별시|광역시|시|도)?(?:에서|으로|이나|이요|로|에|요)?(?![가-힣])")
DESTINATION_HINT = re.compile(r"(?<![가-힣])([가-힣]{2,15}?)(?:으로|로|에)\s*(?:여행|놀러|가고|떠나)")
GENERAL_PLACES = {"어디", "국내", "시골", "바다", "해변", "바닷가", "도시", "근처", "다른곳"}
STYLES = {
    "food": "인기 많은 맛집",
    "cafe": "여유로운 카페 시간",
    "sight": "명소 산책",
}
EXTRA_FIELDS = ("lodging_total", "intercity_total", "intercity_drive_km", "intercity_fuel_entered", "trip_departure", "luggage_storage", "visit_style")
MONEY = r"([\d,]+(?:\.\d+)?)\s*(만|천)?\s*원"
COST_LABELS = {
    "lodging_total": r"숙박비|숙소비|숙소\s*(?:비용|요금)",
    "intercity_total": r"지역\s*간\s*(?:교통비|이동비)|왕복\s*(?:교통비|이동비|기름\s*값|유류비)|왕복\s*기타\s*비용|교통비|이동비|기름\s*값|유류비",
}
PREFERENCE_FIELDS = tuple(TravelPreferences.model_fields)
PACE_LABELS = {"relaxed": "여유롭게", "balanced": "적당한 속도로", "packed": "알차게"}
SKIP_STYLE = re.compile(r"(?:추천대로(?:\s*짜\s*줘)?|잘\s*모르겠어(?:요)?|아무거나(?:\s*좋아)?)[.!\s]*")


def trip_day(text, today):
    if match := re.search(r"(?:(\d{4})년\s*)?(\d{1,2})월\s*(\d{1,2})일", text):
        year = int(match[1]) if match[1] else today.year
        try:
            value = date(year, int(match[2]), int(match[3]))
            if not match[1] and value < today:
                value = value.replace(year=year + 1)
        except ValueError:
            return match[0]
        return value.isoformat()
    if weekday := re.search(r"(?:(이번|다음)\s*주\s*)?([월화수목금토일])요일", text):
        offset = "월화수목금토일".index(weekday[2]) - today.weekday()
        if weekday[1] == "다음" or offset < 0 and weekday[1] is None:
            offset += 7
        return (today + timedelta(days=offset)).isoformat()
    if match := re.search(r"다음\s*주말|(?:이번\s*)?주말|모레|내일|오늘", text):
        word = match[0]
        if word.endswith("주말"):
            saturday = today + timedelta(days=max(0, 5 - today.weekday()))
            if word.startswith("다음"):
                saturday = today + timedelta(days=12 - today.weekday())
            return saturday.isoformat()
        return (today + timedelta(days={"오늘": 0, "내일": 1, "모레": 2}[word])).isoformat()
    return None


def read_message(text, known):
    fields = dict(known)
    match = DESTINATION.search(text) or DESTINATION_HINT.search(text)
    if match and match[1] not in GENERAL_PLACES:
        destination = match[1]
        if destination != fields.get("destination") and not re.search(r"숙소|시작 지점", text):
            fields.pop("accommodation", None)
        fields["destination"] = destination
    elif any(anchor in text for anchor in ANCHORS):
        fields.setdefault("destination", "부산")
    if re.search(r"혼자|나\s*홀로", text):
        fields["people"] = 1
    elif re.search(r"둘이|친구랑|친구와", text):
        fields["people"] = 2
    if re.search(r"여유롭|여유\s*있|느긋|천천히|빡빡하지\s*않", text):
        fields["pace"] = "relaxed"
    elif re.search(r"알차게|빡빡하게|여러\s*곳|많은\s*곳", text):
        fields["pace"] = "packed"
    elif re.search(r"적당한\s*속도|보통\s*속도|균형\s*있", text):
        fields["pace"] = "balanced"
    if re.search(r"적게\s*걷|덜\s*걷|걷기\s*적게|도보\s*최소|많이\s*걷(?:기\s*싫|지\s*않)", text):
        fields["walk_limit"] = 30
    elif re.search(r"많이\s*걸어도|오래\s*걸어도|걷기\s*제한\s*없이", text):
        fields["walk_limit"] = 90
    if "상관없" in text and "예산" in text:
        for key in ("budget", "budget_scope", "budget_period"):
            fields.pop(key, None)
    for label, key in (("숙박비", "lodging_total"), ("지역 간 교통비", "intercity_total")):
        pattern = rf"{label}\s*(?:는|:)?\s*([\d,]+)\s*(만|천)?\s*원\s*(?:을|를)?\s*포함"
        if match := re.search(pattern, text):
            fields[key] = int(match[1].replace(",", "")) * {None: 1, "천": 1000, "만": 10000}[match[2]]
            fields["include_lodging" if key == "lodging_total" else "include_intercity"] = True
    return fields


PACE_REQUESTS = {
    "relaxed": r"여유롭|여유\s*있|여유롭게|느긋|천천히|빡빡하지\s*않|가볍게|쉬엄쉬엄",
    "balanced": r"적당한\s*속도|보통\s*(?:속도|강도)|균형\s*있|적당히|^보통(?:이요|으로|요)?[.!]?$",
    "packed": r"알차게|빡빡하게|빡세게|강도\s*높|여러\s*곳|많은\s*곳",
}
MOVE_REQUESTS = {
    "car": r"자가용|렌터카|렌트카|자동차|차로|차\s*가져|운전해서|차\s*타고",
    "transit": r"대중\s*교통|버스|지하철|기차|철도|KTX",
    "walk": r"도보\s*만|걸어서\s*만|전부\s*걸|도보\s*위주",
}
REQUIRED = {
    "duration": ("몇 박 며칠로 다녀오세요?", "1~3일 코스를 만들 수 있어요. ‘2박 3일’이나 ‘당일치기’처럼 알려주세요.",
                 ["당일치기", "1박 2일", "2박 3일"]),
    "start_date": ("며칠에 출발하세요?", "출발일을 ‘12월 20일’처럼 알려주세요.",
                   ["내일 출발", "모레 출발", "이번 주말 출발"]),
    "daily_budget": ("하루 예산은 얼마로 잡을까요?", "1인이나 일행 전체 하루 예산을 ‘하루 10만 원’처럼 알려주세요.",
                     ["1인 하루 5만 원", "1인 하루 10만 원", "일행 전체 하루 15만 원"]),
    "pace": ("하루를 여유롭게 보낼까요, 보통 속도로 갈까요, 아니면 알차게 돌까요?", "일정 강도는 ‘여유롭게’, ‘보통’, ‘알차게’ 중 골라주세요.",
             ["여유롭게", "보통 속도로", "알차게"]),
    "movement": ("자가용으로 다니세요, 대중교통을 타세요, 아니면 걸어서 다니세요?", "이동 수단을 ‘자가용’, ‘대중교통’, ‘도보만’ 중에서 알려주세요.",
                 ["자가용으로", "대중교통으로", "도보만"]),
    "luggage_storage": ("이동하는 동안 맡겨 둘 짐이 있나요?", "짐 보관이 필요한지도 알려주세요.",
                        ["짐 보관이 필요해요", "짐 보관은 필요 없어요"]),
    "lodging_total": ("일행 전체 숙박비는 얼마인가요?", "숙박 전체 금액을 알려주세요. 무료라면 숙박비 없음이라고 답해 주세요.",
                      ["숙박비 10만 원", "숙박비 없음"]),
    "intercity_total": ("여행지까지 왕복 교통비는 일행 전체 얼마인가요?",
                        "왕복 교통비를 알려주세요. 별도 교통비가 없으면 교통비 없음이라고 답해 주세요.",
                        ["왕복 교통비 5만 원", "교통비 없음"]),
    "trip_departure": ("자가용 여행은 어디에서 출발하세요?",
                       "출발할 도시나 장소를 알려주세요. 예를 들어 ‘서울역’이나 ‘수원시청’처럼요.",
                       ["여행지에서 출발"]),
}


def calendar_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def apply_dates(text, fields, today, known, pending):
    explicit = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", text)
    korean_dates = list(re.finditer(r"(?:(?:\d{4})년\s*)?\d{1,2}월\s*\d{1,2}일", text))
    if len(korean_dates) >= 2 and not explicit:
        explicit = [trip_day(match[0], today) for match in korean_dates[:2]]
    start = explicit[0] if explicit else trip_day(text, today)
    if not explicit and korean_dates and (begin := calendar_date(start)):
        tail = text[korean_dates[0].end():]
        if short_end := re.match(r"\s*(?:~|～|–|부터)\s*(\d{1,2})일", tail):
            try:
                explicit = [start, begin.replace(day=int(short_end[1])).isoformat()]
            except ValueError:
                explicit = [start, None]
    if start is None and pending == "start_date" and (short := re.fullmatch(r"\s*(\d{1,2})일(?:에|이요|요)?\s*[.!]?", text)):
        try:
            value = today.replace(day=int(short[1]))
            if value < today:
                value = (today.replace(day=28) + timedelta(days=4)).replace(day=int(short[1]))
            start = value.isoformat()
        except ValueError:
            pass
    duration_text = re.sub(r"(?<!\d)\d{4}-\d{2}-\d{2}|\d{1,2}월\s*\d{1,2}일", "", text)
    nights = re.search(r"(\d{1,2})\s*박(?:\s*(\d{1,2})\s*일)?", duration_text)
    days = re.search(r"(?<!\d)(\d{1,2})\s*일\s*(?:동안|간|일정)", duration_text)
    if not days and not start and pending == "duration":
        days = re.fullmatch(r"\s*(\d{1,2})\s*일(?:이요|로|요)?[.!]?\s*", duration_text)
    prior_start, prior_end = calendar_date(known.get("start_date")), calendar_date(known.get("end_date"))
    length = known.get("duration")
    if prior_start and prior_end and length is None:
        length = (prior_end - prior_start).days + 1
    if len(explicit) >= 2:
        begin, end = map(calendar_date, explicit[:2])
        length = (end - begin).days + 1 if begin and end else 0
    elif nights:
        length = int(nights[1]) + 1
        if nights[2] and int(nights[2]) != length:
            length = 0
    elif days:
        length = int(days[1])
    elif re.search(r"당일치기|당일\s*여행|하루만", text):
        length = 1

    fields.pop("end_date", None)
    if start or prior_start:
        fields["start_date"] = start or prior_start.isoformat()
    else:
        fields.pop("start_date", None)
    if length is not None:
        fields["duration"] = length


def read_departure(text, pending):
    local = re.compile(r"여행지\s*(?:에서\s*출발|(?:안|내부)\s*(?:에서)?만\s*(?:운전|이동))")
    if local.search(text):
        return None, local.sub("", text).strip(" ,.\t"), True
    labeled = re.search(r"(?:출발지|출발\s*지점)\s*(?:은|는|:|=)\s*([^,.;!?\n]+)", text)
    if labeled:
        origin = re.split(r"이고|이고요|이에요|예요|입니다|에서|\s+목적지", labeled[1], maxsplit=1)[0].strip()
        if origin:
            end = labeled.start(1) + len(origin)
            rest = (text[:labeled.start()] + " " + text[end:]).strip(" ,.\t")
            return origin[:150], rest, False
    match = re.search(
        r"(?<![\w])([가-힣A-Za-z0-9-]+(?:[ \t]+[가-힣A-Za-z0-9-]+){0,3})\s*에서\s*"
        r"(?:출발(?:해서|해요|합니다|할게요|할래요|할 예정)?|떠나(?:서|요)?)",
        text,
    )
    if match:
        departure = re.sub(r"^(?:(?:오늘|내일|모레|아침|오전|오후|저녁|저는|나는)\s+)+", "", match[1]).strip()
        if departure:
            return departure[:150], (text[:match.start()] + " " + text[match.end():]).strip(), False
    if pending == "trip_departure":
        answer = re.sub(r"^(?:출발지|출발\s*지점)(?:은|는|\s*:)\s*", "", text)
        bare = re.sub(r"(?:입니다|이에요|이요|예요|에서|요)?[.!\s]*$", "", answer).strip()
        if (re.fullmatch(r"[가-힣A-Za-z0-9-]+(?:[ \t]+[가-힣A-Za-z0-9-]+){0,4}", bare)
                and not re.search(r"모르겠|아무|추천|왕복|\d+\s*(?:박|일|시|원|km)|예산|비용|기름|숙박|여유|대중교통", bare)):
            return bare[:150], "", False
    return None, text, False


def apply_costs(text, fields, known, pending):
    budget_text = text
    for key in (*COST_LABELS, "intercity_drive_km", "intercity_fuel_entered"):
        if key in known:
            fields[key] = known[key]
        else:
            fields.pop(key, None)
    fuel_given = False
    for key, label in COST_LABELS.items():
        expression = rf"(?:{label})\s*(?:는|:|총)?\s*(?:일행\s*전체\s*)?{MONEY}"
        match = re.search(expression, text)
        bare = re.fullmatch(MONEY + r"(?:이요|요)?[.!]?", text) if pending == key else None
        if amount := match or bare:
            fields[key] = int(float(amount[1].replace(",", "")) * {"만": 10000, "천": 1000, None: 1}[amount[2]])
            budget_text = re.sub(expression, "", budget_text) if match else ""
            if key == "intercity_total":
                fuel_given = bool(re.search(r"기름\s*값|유류비", amount[0]))
                fields["intercity_fuel_entered"] = fuel_given
                if fuel_given:
                    fields.pop("intercity_drive_km", None)
        elif re.search(rf"(?:{label})\s*(?:는|은|가|이)?\s*(?:없|무료|0\s*원)", text) or (
            pending == key and re.fullmatch(r"(?:없어요|없음|무료예요|무료)[.!]?", text)
        ):
            fields[key] = 0
            if key == "intercity_total":
                fields.pop("intercity_fuel_entered", None)
    if fields.get("movement") == "car" and not fuel_given:
        if distance := re.search(r"왕복\s*(?:거리\s*)?(\d{1,4})\s*(?:km|킬로미터|킬로)", text, re.I):
            fields["intercity_drive_km"] = int(distance[1])
        elif re.search(r"여행지\s*(?:안|내부)\s*(?:에서)?만\s*(?:운전|이동)", text):
            fields["intercity_drive_km"] = 0
        if "intercity_drive_km" in fields and fields.pop("intercity_fuel_entered", False):
            fields.pop("intercity_total", None)
    elif fields.get("movement") != "car":
        fields.pop("intercity_drive_km", None)
        if fields.pop("intercity_fuel_entered", False):
            fields.pop("intercity_total", None)
    return budget_text


def apply_explicit_inputs(text, fields, known, pending):
    for key in ("pace", "movement", "luggage_storage"):
        if key in known:
            fields[key] = known[key]
        else:
            fields.pop(key, None)
    for value, pattern in PACE_REQUESTS.items():
        if re.search(pattern, text):
            fields["pace"] = value
            break
    transport = re.sub(
        rf"(?:{MOVE_REQUESTS['car']})\s*(?:으로|로|은|는|을|도)?\s*(?:없이|안\s*타|말고|아니|제외)",
        "", text,
    )
    for value, pattern in MOVE_REQUESTS.items():
        if re.search(pattern, transport):
            fields["movement"] = value
            break
    if re.search(r"(?:짐\s*)?(?:보관|맡길|맡겨).{0,8}(?:필요 없|안 해|안\s*해도|괜찮)|짐\s*(?:없|안\s*가져)", text):
        fields["luggage_storage"] = False
    elif re.search(r"짐.{0,8}(?:맡기|맡겨|보관|많|들고)|캐리어", text) or (
        pending == "luggage_storage" and bool(re.match(r"^(?:필요|네|응)", text))
    ):
        fields["luggage_storage"] = True
    elif pending == "luggage_storage" and re.match(r"^(?:아니|없|괜찮)", text):
        fields["luggage_storage"] = False

    budget_text = apply_costs(text, fields, known, pending)
    amount = re.search(MONEY, budget_text)
    daily = bool(re.search(r"하루|하루에|매일|일일|1일\s*기준", budget_text))
    total = bool(re.search(r"전체\s*예산|총\s*예산|여행\s*전체|총\s*[\d,]", budget_text))
    for key in ("budget", "budget_period"):
        if key in known:
            fields[key] = known[key]
        else:
            fields.pop(key, None)
    if amount and (daily or total or pending == "daily_budget" or "예산" in budget_text):
        fields["budget"] = int(float(amount[1].replace(",", "")) * {"만": 10000, "천": 1000, None: 1}[amount[2]])
        if total and not daily:
            fields["budget_period"] = "trip"
        elif daily or pending == "daily_budget":
            fields["budget_period"] = "day"
        else:
            fields.pop("budget_period", None)
    elif daily and type(fields.get("budget")) is int and "기준" in budget_text:
        fields["budget_period"] = "day"
    if "예산" in text and "상관없" in text:
        fields.pop("budget", None)
        fields.pop("budget_period", None)


def missing_requirement(fields, today):
    if fields.get("movement") == "car" and not fields.get("trip_departure"):
        return "trip_departure"
    if fields.get("duration") not in (1, 2, 3):
        return "duration"
    start = calendar_date(fields.get("start_date"))
    if start is None or start < today:
        return "start_date"
    budget = fields.get("budget")
    if fields.get("budget_period") != "day" or type(budget) is not int or not 0 <= budget <= 100_000_000:
        return "daily_budget"
    if fields.get("pace") not in PACE_LABELS:
        return "pace"
    if fields.get("movement") not in MOVE_REQUESTS:
        return "movement"
    if fields["movement"] != "car" and not isinstance(fields.get("luggage_storage"), bool):
        return "luggage_storage"
    if fields["duration"] > 1 and "lodging_total" not in fields:
        return "lodging_total"
    if fields["movement"] != "car" and "intercity_total" not in fields:
        return "intercity_total"
    return None


def proposal_for(fields, today):
    if "duration" in fields and fields["duration"] not in (1, 2, 3):
        raise ValueError("며칠로 줄여 볼까요? Trip Mate는 1~3일 일정을 만들 수 있어요.")
    draft = {
        "start_date": (today + timedelta(days=1)).isoformat(),
        "arrival_time": "10:00", "departure_time": "18:00",
        "accommodation": "해운대" if fields["destination"] == "부산" else fields["destination"],
        "suggest_lodging": "accommodation" not in fields,
        "people": 1, "budget": 100000, "budget_period": "day", "budget_scope": "person",
        "lodging_total": 0, "intercity_total": 0,
        "interests": list(STYLES), "movement": "transit", "walk_limit": 45, "pace": "balanced",
        **{key: value for key, value in fields.items() if key != "duration"},
        "include_lodging": True, "include_intercity": True,
    }
    if "end_date" not in draft:
        try:
            start = date.fromisoformat(draft["start_date"])
        except (TypeError, ValueError):
            draft["end_date"] = draft["start_date"]
        else:
            try:
                draft["end_date"] = (start + timedelta(days=fields.get("duration", 1) - 1)).isoformat()
            except OverflowError:
                raise ValueError("여행 시작일을 다시 알려 주시겠어요?") from None
    return Conditions.model_validate(draft).model_dump(mode="json")


def plan_reply(text, confirmed, previous_reply, saved_preferences):
    today = datetime.now(KOREA).date()
    known = {
        key: value for key, value in confirmed.items()
        if key in (*QUESTIONS, *EXTRA_FIELDS, *PREFERENCE_FIELDS, "duration") and value is not None
    }
    profile = {key: saved_preferences[key] for key in PREFERENCE_FIELDS if key in saved_preferences}
    pending = confirmed.get("pending_question")
    departure, message, local_departure = read_departure(text, pending)
    if message:
        fields, warning, follow_up, source = extract_requirements(
            message, read_message(message, known),
            context={"previous_reply": previous_reply,
                     "confirmed": {key: value for key, value in known.items() if key != "trip_departure"},
                     "saved_preferences": profile, "today": today.isoformat()},
        )
    else:
        fields, warning, follow_up, source = dict(known), None, None, "rules"
    for pattern, keys in (
        (r"\d{4}-\d{2}-\d{2}|\d{1,2}\s*월|오늘|내일|모레|주말|[월화수목금토일]요일|다음\s*주",
         ("start_date", "end_date")),
        (r"\d{1,2}:\d{2}|(?:\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*시|정오|자정",
         ("arrival_time", "departure_time")),
    ):
        if not re.search(pattern, text):
            for key in keys:
                fields.pop(key, None)
                if key in known:
                    fields[key] = known[key]
    apply_dates(text, fields, today, known, pending)
    apply_explicit_inputs(text, fields, known, pending)
    if local_departure and fields.get("destination"):
        fields["trip_departure"] = fields.get("accommodation") or (
            "해운대" if fields["destination"] == "부산" else fields["destination"]
        )
        fields["intercity_drive_km"] = 0
    elif departure:
        fields["trip_departure"] = departure
        if departure != known.get("trip_departure"):
            fields.pop("intercity_drive_km", None)
    if fields.get("trip_departure") and not fields.get("intercity_fuel_entered") and not local_departure:
        fields.pop("intercity_drive_km", None)
    if re.search(r"무료|공짜|입장료\s*(?:가\s*)?없|돈(?:이|을)?\s*(?:안|들지\s*않)", text) and re.search(
        r"산책|관광|명소|코스|공원|해변|갈\s*곳", text
    ):
        fields["visit_style"] = "free_sights"
    elif re.search(r"(?:관광|산책|명소)\s*만|(?:맛집|카페|식당).{0,10}(?:빼고|제외)", text):
        fields["visit_style"] = "sights"
    elif re.search(r"(?:맛집|카페|식당)\s*도.{0,10}(?:넣|추천|가고|들르)|(?:유료|입장료).{0,5}(?:괜찮|상관없)", text):
        fields["visit_style"] = "mixed" if re.search(r"맛집|카페|식당", text) else "sights"
    if fields.get("visit_style") in ("sights", "free_sights"):
        fields["interests"] = ["sight"]
    effective = {**profile, **fields}
    skipped = confirmed.get("style_skipped") is True or SKIP_STYLE.fullmatch(text) is not None
    previous_temporary = confirmed.get("trip_only_preferences")
    temporary = {key for key in PREFERENCE_FIELDS
                 if isinstance(previous_temporary, list) and key in previous_temporary}
    changed = {key for key in PREFERENCE_FIELDS if fields.get(key) != known.get(key)}
    if re.search(r"이번\s*(?:만|엔|에는|여행만|여행에서는)", text):
        temporary.update(changed)
    else:
        temporary.difference_update(changed)
    result = {
        "fields": {**fields, "style_skipped": skipped, "trip_only_preferences": sorted(temporary)},
        "warning": warning, "proposal": None, "suggestions": [], "analysis_source": source,
        "applied_preferences": {key: value for key, value in profile.items() if key not in fields},
    }

    def question(topic, fallback):
        if follow_up and follow_up.get("topic") == topic:
            message = follow_up.get("question")
            if isinstance(message, str):
                message = message.strip()
                mentions_profile = re.search(
                    r"(?:저장|기억|기록).{0,12}(?:취향|선호)|(?:취향|선호).{0,12}(?:저장|기억|반영)",
                    message,
                )
                if (len(message) <= 150 and message.count("?") == 1 and message.endswith(("요?", "니까?"))
                        and message not in previous_reply and not mentions_profile):
                    result["question_source"] = "gemini"
                    result["analysis_source"] = "gemini"
                    return message
        result["question_source"] = "rules"
        return fallback

    if not isinstance(fields.get("destination"), str) or not fields["destination"].strip():
        prompt = question("destination", "어디로 떠나고 싶으세요?")
        return {**result, "reply": prompt,
                "suggestions": ["부산으로 갈래요", "경주로 갈래요", "서울로 갈래요"]}
    if topic := missing_requirement(fields, today):
        prompt, clarify, choices = REQUIRED[topic]
        if topic == "duration" and "duration" in fields:
            prompt = clarify
        if topic == "start_date" and "start_date" in fields:
            prompt = "오늘 이후의 출발일을 알려주세요."
        result["fields"]["pending_question"] = topic
        result["question_source"] = "rules"
        return {**result, "reply": clarify if pending == topic else prompt, "suggestions": choices}

    try:
        proposal = proposal_for(effective, today)
    except ValidationError as error:
        issue = error.errors()[0]
        if issue["loc"]:
            key = issue["loc"][0]
            question = QUESTIONS.get(key, "입력한 조건을 다시 알려 주시겠어요?")
            reply = f"그 조건을 일정에 넣으려면 한 번만 확인할게요. {question}"
        elif fields.get("include_lodging") and "lodging_total" not in fields:
            reply = "숙박비는 일행 전체로 얼마를 포함할까요? 예를 들어 ‘숙박비 10만 원 포함’이라고 보내 주세요."
        elif fields.get("include_intercity") and "intercity_total" not in fields:
            reply = "지역 간 교통비는 일행 전체로 얼마를 포함할까요? 예를 들어 ‘지역 간 교통비 5만 원 포함’이라고 보내 주세요."
        else:
            reply = issue["msg"].removeprefix("Value error, ")
        return {**result, "reply": reply}
    except ValueError as error:
        return {**result, "reply": str(error), "suggestions": ["당일치기로", "1박 2일로", "2박 3일로"]}

    if not skipped and not effective.get("interests"):
        prompt = question("interests", "카페에서 쉬는 여행과 명소를 둘러보는 여행 중 어떤 쪽이 더 끌리세요?")
        return {**result, "reply": prompt,
                "suggestions": ["카페 위주로", "무료 산책·관광만", "관광만", "인기 많은 맛집 위주로", "추천대로 짜줘"]}

    reply = "조건이 모였어요. 추천 코스를 열어볼까요?"
    if reply == previous_reply:
        reply = "새 조건으로 추천 코스를 볼 수 있어요."
    suggestions = []
    if "people" not in fields:
        reply = question("people", "이번엔 몇 분이 함께 가세요?")
        suggestions = ["혼자 갈래요", "둘이 갈래요", "총 3명이에요"]
    offer = {key: proposal[key] for key in PREFERENCE_FIELDS
             if key in fields and key not in temporary and proposal[key] != profile.get(key)}
    return {**result, "reply": reply, "suggestions": suggestions,
            "proposal": proposal, "preference_offer": offer}
