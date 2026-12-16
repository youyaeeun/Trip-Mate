from datetime import date, time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Category = Literal["food", "cafe", "sight"]
Movement = Literal["walk", "transit", "car"]
Pace = Literal["relaxed", "balanced", "packed"]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Credentials(Input):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password", mode="before")
    @classmethod
    def check_password(cls, value):
        if isinstance(value, str) and value != value.strip():
            raise ValueError("비밀번호 앞뒤 공백을 제거해 주세요.")
        return value


class ParseRequest(Input):
    text: str = Field(min_length=1, max_length=2000)
    confirmed: dict = Field(default_factory=dict)


class PlanningMessage(ParseRequest):
    previous_reply: str = Field(default="", max_length=1000)


class Point(Input):
    lat: float = Field(ge=33, le=39)
    lon: float = Field(ge=124, le=132)


class ProfileUpdate(Input):
    nickname: str = Field(min_length=1, max_length=20)

    @field_validator("nickname")
    @classmethod
    def nickname_without_email(cls, value):
        if "@" in value or not value.isprintable():
            raise ValueError("이메일 주소 없이 한 줄로 닉네임을 입력해 주세요.")
        return value


class TravelPreferences(Input):
    interests: list[Category] | None = Field(default=None, min_length=1, max_length=3)
    movement: Movement | None = None
    walk_limit: int | None = Field(default=None, ge=1, le=180)
    pace: Pace | None = None


class CourseConfirmation(Input):
    version: int = Field(ge=1)


class CoursePublication(CourseConfirmation):
    published: bool


class PhotoPublication(Input):
    shared: bool
    confirmed_version: int | None = Field(default=None, ge=1)


class Conditions(Input):
    destination: str = Field(default="부산", min_length=1, max_length=100)
    start_date: date
    end_date: date
    arrival_time: time
    departure_time: time
    accommodation: str = Field(min_length=1, max_length=150)
    people: int = Field(ge=1, le=20)
    budget: int = Field(ge=0, le=100_000_000)
    budget_period: Literal["day", "trip"]
    budget_scope: Literal["person", "group"]
    include_lodging: bool
    include_intercity: bool
    lodging_total: int = Field(default=0, ge=0, le=100_000_000)
    intercity_total: int = Field(default=0, ge=0, le=100_000_000)
    intercity_drive_km: int | None = Field(default=None, ge=0, le=3000)
    trip_departure: str | None = Field(default=None, min_length=1, max_length=150)
    intercity_fuel_entered: bool = False
    interests: list[Category] = Field(min_length=1, max_length=3)
    movement: Movement
    walk_limit: int = Field(ge=1, le=180)
    pace: Pace | None = None
    save_preferences: bool = False
    suggest_lodging: bool = False
    luggage_storage: bool = False
    visit_style: Literal["mixed", "sights", "free_sights"] = "mixed"

    @model_validator(mode="after")
    def check_trip(self):
        if not 0 <= (self.end_date - self.start_date).days <= 2:
            raise ValueError("1~3일 일정의 시작일과 종료일을 확인해 주세요.")
        if self.arrival_time.tzinfo or self.departure_time.tzinfo:
            raise ValueError("도착·출발 시각은 한국 현지 시각으로 입력해 주세요.")
        if self.start_date == self.end_date and self.arrival_time >= self.departure_time:
            raise ValueError("당일 여행의 출발 시각은 도착 이후여야 합니다.")
        if self.include_lodging and "lodging_total" not in self.model_fields_set:
            raise ValueError("포함할 숙박비 총액을 입력해 주세요.")
        if (self.include_intercity and "intercity_total" not in self.model_fields_set
                and (self.movement != "car" or (self.intercity_drive_km is None and self.trip_departure is None))):
            raise ValueError("포함할 지역 간 교통비 총액을 입력해 주세요.")
        return self


class PlanningReply(BaseModel):
    fields: dict
    reply: str
    analysis_source: Literal["gemini", "rules"]
    warning: str | None = None
    proposal: Conditions | None = None
    suggestions: list[str]
    question_source: Literal["gemini", "rules"] | None = None
    applied_preferences: dict
    preference_offer: dict = Field(default_factory=dict)


class ReplanRequest(Input):
    day: date
    request: str = Field(min_length=1, max_length=500)
    starting_place: str = Field(default="", max_length=150)
    starting_point: Point | None = None


class ReplacementRequest(Input):
    base_version: int = Field(ge=1)
    excluded_place_ids: list[Annotated[str, Field(min_length=1, max_length=150)]] = Field(
        default_factory=list, max_length=40,
    )


class ItemUpdate(Input):
    completed: bool
    locked: bool
    base_version: int = Field(ge=1)
