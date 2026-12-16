from dataclasses import dataclass
from datetime import datetime, time, timedelta
from functools import lru_cache

from opening_hours import OpeningHours, State


@dataclass(frozen=True)
class PublishedHours:
    city: str
    names: tuple[str, ...]
    area: str
    category: str
    rule: str
    url: str
    indoor: bool = False
    free: bool = False


# Published venue rules, bound to a city and branch. Rules represent public admission
# or the named branch's regular service, not events or a different business in the building.
OFFICIAL_HOURS = (
    PublishedHours("부산", ("동백공원", "동백섬"), "해운대구", "sight", "24/7",
                   "https://www.visitbusan.net/index.do?menuCd=DOM_000000201001001000&uc_seq=284", free=True),
    PublishedHours("부산", ("금수복국 해운대본점", "금수복국 해운대점", "금수복국 본점"), "중동1로43번길23",
                   "food", "24/7", "https://www.visitbusan.net/index.do?menuCd=DOM_000000201002002001&uc_seq=1604", True),
    PublishedHours("부산", ("해운대암소갈비집", "해운대소문난암소갈비집"), "중동2로10번길32-10", "food",
                   "11:30-15:10,16:30-22:00; PH off",
                   "https://www.visitbusan.net/index.do?menuCd=DOM_000000201002002000&ucg_seq=8", True),
    PublishedHours("부산", ("아델라7", "아델라7 본점", "아델라7 좌동점"), "좌동로111", "cafe", "09:00-23:00; PH 09:00-23:00",
                   "https://english.visitkorea.or.kr/svc/whereToGo/locIntrdn/rgnContentsView.do?vcontsId=75382", True),
    PublishedHours("경주", ("월정교",), "교동274", "sight", "09:00-22:00; PH 09:00-22:00",
                   "https://english.visitkorea.or.kr/svc/whereToGo/locIntrdn/rgnContentsView.do?vcontsId=57372", free=True),
    PublishedHours("경주", ("경주계림", "계림"), "경주시", "sight", "24/7",
                   "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=d1862e5a-f502-4272-ae4c-e44fa2d0f224", free=True),
    PublishedHours("경주", ("보문정",), "경주시", "sight", "24/7",
                   "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=470a9824-b101-439e-a30a-2e683df3fca4", free=True),
    PublishedHours("경주", ("빛꾸리",), "손효자길16-1", "cafe", "11:00-20:00; Tu off",
                   "https://korean.visitkorea.or.kr/detail/rem_detail.do?cotid=aac830ab-40ae-4e9b-80d8-2d56a7a56c71", True),
    PublishedHours("서울", ("청계천", "청계광장"), "서울", "sight", "24/7",
                   "https://korean.visitseoul.net/nature/청계천/KOP000034", free=True),
    PublishedHours("서울", ("퍼블릭가든",), "청계천로199", "cafe", "10:00-19:00",
                   "https://korean.visitseoul.net/area/2024-publicgarden/KOP49ib1g", True),
)


@lru_cache(maxsize=512)
def rule_windows(rule, day):
    if not isinstance(rule, str) or len(rule) > 400:
        return None
    start = datetime.combine(day, time.min)
    end = start + timedelta(days=1)
    try:
        schedule = OpeningHours(rule, country="KR")
        if rule.strip() != "24/7" and "PH" not in rule and OpeningHours("PH 00:00-24:00", country="KR").is_open(start):
            return None
        return tuple(
            (int((opening - start).total_seconds() // 60),
             int((closing - start).total_seconds() // 60))
            for opening, closing, state, note in schedule.intervals(start, end) if state == State.OPEN and not note
        )
    except (ValueError, OverflowError):
        return None


def visit_windows(by_date, legacy_hours, day):
    if by_date is not None:
        return by_date.get(day)
    return (legacy_hours,) if legacy_hours else None


def next_open_start(earliest, length, windows):
    if windows is None:
        return earliest
    for opening, closing in windows:
        start = max(earliest, opening)
        if start + length <= closing:
            return start
    return None
