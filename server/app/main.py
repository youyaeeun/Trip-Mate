from base64 import b64decode
from binascii import Error as Base64Error
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import date
from hashlib import pbkdf2_hmac, sha256
from heapq import nlargest
import logging
import os
import secrets
from time import monotonic, time
from typing import Annotated
from uuid import UUID

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, select, update, text
from starlette.concurrency import run_in_threadpool
from sqlalchemy.exc import IntegrityError

from .conversation import plan_reply
from .db import Base, CoursePhoto, CourseRecommendation, Draft, LoginSession, Run, Session, Trip, TripMemory, User, UserProfile, Version, engine, timestamp
from .memory_images import InvalidMemoryImage, MAX_MEMORY_PHOTO_BYTES, normalize_memory_image
from .planner import analyze, coords, generate, replan, replace_course_visit
from .recommendations import MIN_SIMILARITY, course_preview, course_score, public_course, published_courses, shared_course
from .schemas import (Conditions, CourseConfirmation, CoursePublication, Credentials, ItemUpdate,
                      ParseRequest, PhotoPublication, PlanningMessage, PlanningReply, ProfileUpdate, ReplacementRequest,
                      ReplanRequest, TravelPreferences)
from .tools import Tools, weather

log = logging.getLogger(__name__)
RUNNING = ("queued", "searching", "planning", "validating")


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    with Session.begin() as db:
        db.execute(update(Run).where(Run.stage.in_(RUNNING)).values(
            stage="failed", error="서버가 재시작되었습니다. 다시 생성해 주세요."))
    yield


app = FastAPI(title="Trip Mate API", version="0.1.0", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    # Pydantic's raw errors can include the original request input.
    details = [{"field": ".".join(map(str, item["loc"][1:])), "message": item["msg"]}
               for item in error.errors()]
    return JSONResponse(status_code=422, content={"detail": details})


def session():
    with Session() as db:
        yield db


Db = Annotated[Session.class_, Depends(session)]


def password_hash(password, salt):
    return pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 600_000).hex()


def token_digest(token):
    return sha256(token.encode()).hexdigest()


def login_token(db, user):
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(digest=token_digest(token), user_id=user.id, expires_at=int(time()) + 7 * 86400))
    db.commit()
    return {"token": token, "email": user.email, **profile_json(db.get(UserProfile, user.id))}


def authenticated(db: Db, auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if auth:
        login = db.get(LoginSession, token_digest(auth.credentials))
        if login and login.expires_at > time():
            user = db.get(User, login.user_id)
            if user:
                return user
    raise HTTPException(401, "다시 로그인해 주세요.", headers={"WWW-Authenticate": "Bearer"})


Account = Annotated[User, Depends(authenticated)]


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "데이터베이스에 연결할 수 없습니다.") from None
    return {"status": "ok", "database": engine.dialect.name}


@app.post("/auth/register", status_code=201)
def register(data: Credentials, db: Db):
    salt = secrets.token_hex(16)
    user = User(email=data.email.lower(), password=f"{salt}:{password_hash(data.password, salt)}")
    db.add(user)
    try:
        db.flush()
        return login_token(db, user)
    except IntegrityError:
        raise HTTPException(409, "이미 등록된 이메일입니다.") from None


@app.post("/auth/login")
def login(data: Credentials, db: Db):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    salt, expected = user.password.split(":") if user else ("00" * 16, "0" * 64)
    matches = secrets.compare_digest(password_hash(data.password, salt), expected)
    if not (user and matches):
        raise HTTPException(401, "이메일 또는 비밀번호를 확인해 주세요.")
    return login_token(db, user)


@app.post("/auth/logout", status_code=204)
def logout(db: Db, user: Account, auth: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]):
    db.delete(db.get(LoginSession, token_digest(auth.credentials)))
    db.commit()
    return Response(status_code=204)


@app.post("/trip-requirements/parse")
def parse(data: ParseRequest, user: Account):
    return analyze(data.text, {**user.preferences, **data.confirmed})


@app.post("/trip-requirements/conversation", response_model=PlanningReply, response_model_exclude_unset=True)
def planning_conversation(data: PlanningMessage, user: Account):
    started = monotonic()
    reply = plan_reply(data.text, data.confirmed, data.previous_reply, user.preferences)
    logging.getLogger("uvicorn.error").info(
        "Trip chat completed in %.2fs (source=%s, fallback=%s)",
        monotonic() - started, reply["analysis_source"], bool(reply.get("warning")),
    )
    return reply


def update_travel_preferences(db, user, changes):
    if changes:
        # Acquire a write lock before merging so overlapping saves preserve unrelated fields.
        db.execute(update(User).where(User.id == user.id).values(preferences=User.preferences)
                   .execution_options(synchronize_session=False))
        db.refresh(user, ["preferences"])
        user.preferences = {**user.preferences, **changes}
    return user.preferences


def profile_json(profile):
    return {"nickname": profile.nickname if profile else ""}


@app.get("/me/profile")
def get_profile(db: Db, user: Account, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return profile_json(db.get(UserProfile, user.id))


@app.put("/me/profile")
def edit_profile(data: ProfileUpdate, db: Db, user: Account):
    # Serialize first-time profile creation with edits on both supported databases.
    db.execute(update(User).where(User.id == user.id).values(preferences=User.preferences)
               .execution_options(synchronize_session=False))
    profile = db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id, nickname=data.nickname)
        db.add(profile)
    else:
        profile.nickname = data.nickname
    db.commit()
    return profile_json(profile)


@app.patch("/me/travel-preferences")
def save_travel_preferences(data: TravelPreferences, db: Db, user: Account):
    updated = update_travel_preferences(db, user, data.model_dump(mode="json", exclude_none=True))
    db.commit()
    return updated


def owned_trip(db, user, trip_id):
    trip = db.get(Trip, trip_id)
    if not trip or trip.user_id != user.id:
        raise HTTPException(404, "여행을 찾을 수 없습니다.")
    return trip


def lock_trip(db, trip):
    # Serialize trip writes on both SQLite and PostgreSQL using the parent row.
    claim = db.execute(update(Trip).where(Trip.id == trip.id).values(current_version=Trip.current_version))
    if claim.rowcount != 1:
        raise HTTPException(404, "여행을 찾을 수 없습니다.")


def trip_json(trip):
    return {"id": trip.id, "conditions": trip.conditions, "current_version": trip.current_version,
            "created_at": trip.created_at}


def version_summary(version):
    return {"id": version.id, "number": version.number, "reason": version.reason,
            "created_at": version.created_at}


def version_json(version):
    return {**version_summary(version), "plan": version.plan}


def find_version(db, trip, number):
    version = db.scalar(select(Version).where(Version.trip_id == trip.id, Version.number == number))
    if version is None:
        raise HTTPException(404, "저장된 일정 버전이 없습니다.")
    return version


def save_version(db, trip, expected, plan, reason):
    next_number = expected + 1
    claim = db.execute(update(Trip).where(Trip.id == trip.id, Trip.current_version == expected)
                       .values(current_version=next_number))
    if claim.rowcount != 1:
        raise HTTPException(409, "일정이 변경되었습니다. 최신 일정을 열고 다시 시도해 주세요.")
    version = Version(trip_id=trip.id, number=next_number, plan=plan, reason=reason)
    db.add(version)
    db.flush()
    return version


@app.post("/trips", status_code=201)
def create_trip(data: Conditions, db: Db, user: Account):
    if data.save_preferences:
        update_travel_preferences(db, user, data.model_dump(
            include=set(TravelPreferences.model_fields), mode="json", exclude_none=True))
    trip = Trip(user_id=user.id, conditions=data.model_dump(mode="json"))
    db.add(trip)
    db.commit()
    return trip_json(trip)


@app.get("/trips")
def trips(db: Db, user: Account):
    rows = db.scalars(select(Trip).where(Trip.user_id == user.id).order_by(Trip.created_at.desc(), Trip.id))
    return [trip_json(trip) for trip in rows]


@app.get("/trips/{trip_id}")
def trip_detail(trip_id: str, db: Db, user: Account):
    return trip_json(owned_trip(db, user, trip_id))


@app.delete("/trips/{trip_id}", status_code=204)
def delete_trip(trip_id: str, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    lock_trip(db, trip)
    running = db.scalar(select(Run.id).where(Run.trip_id == trip.id, Run.stage.in_(RUNNING)).limit(1))
    if running is not None:
        raise HTTPException(409, "일정 생성이 끝난 뒤 여행을 삭제해 주세요.")
    for model in (CoursePhoto, CourseRecommendation, Draft, Run, Version, TripMemory):
        db.execute(delete(model).where(model.trip_id == trip.id))
    db.delete(trip)
    db.commit()
    return Response(status_code=204)


def run_json(run):
    return {"id": run.id, "stage": run.stage, "error": run.error,
            "tool_calls": run.tool_calls, "duration_ms": run.duration_ms}


def run_generation(run_id, trip_id, conditions):
    start = monotonic()
    tools = Tools()

    def progress(stage):
        with Session.begin() as db:
            db.get(Run, run_id).stage = stage

    try:
        plan = generate(Conditions.model_validate(conditions), tools, progress)
        with Session.begin() as db:
            trip = db.get(Trip, trip_id)
            if trip.current_version == 0:
                try:
                    save_version(db, trip, 0, plan, "최초 일정 생성")
                except HTTPException as error:
                    if error.status_code != 409:
                        raise
            run = db.get(Run, run_id)
            run.stage, run.tool_calls = "done", tools.calls
            run.duration_ms = round((monotonic() - start) * 1000)
    except Exception as error:
        if not isinstance(error, ValueError):
            log.error("Generation failed (%s)", type(error).__name__)
        with Session.begin() as db:
            run = db.get(Run, run_id)
            run.stage = "failed"
            run.error = str(error)[:1000] if isinstance(error, ValueError) else "생성 중 오류가 발생했습니다. 다시 시도해 주세요."
            run.tool_calls = tools.calls
            run.duration_ms = round((monotonic() - start) * 1000)


@app.post("/trips/{trip_id}/generation-runs", status_code=202)
def start_generation(trip_id: str, tasks: BackgroundTasks, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    if trip.current_version:
        raise HTTPException(409, "확정 일정이 있습니다. 여행 계획 채팅에서 일정 변경을 요청해 주세요.")
    lock_trip(db, trip)
    db.refresh(trip)
    if trip.current_version:
        raise HTTPException(409, "확정 일정이 있습니다. 여행 계획 채팅에서 일정 변경을 요청해 주세요.")
    run = db.scalar(select(Run).where(Run.trip_id == trip.id, Run.stage.in_(RUNNING)).limit(1))
    if run is None:
        run = Run(trip_id=trip.id)
        db.add(run)
        db.commit()
        tasks.add_task(run_generation, run.id, trip.id, trip.conditions)
    return run_json(run)


@app.get("/trips/{trip_id}/runs/{run_id}")
def run_detail(trip_id: str, run_id: str, db: Db, user: Account):
    owned_trip(db, user, trip_id)
    run = db.get(Run, run_id)
    if not run or run.trip_id != trip_id:
        raise HTTPException(404, "생성 요청을 찾을 수 없습니다.")
    return run_json(run)


MAX_MEMORY_BODY_BYTES = 4 * ((MAX_MEMORY_PHOTO_BYTES + 2) // 3) + 4_096
MEMORY_PAGE_SIZE = 12


def trip_recommendation(db, trip):
    return db.scalar(select(CourseRecommendation).where(CourseRecommendation.trip_id == trip.id))


def clear_photo_shares(db, trip_id):
    db.execute(delete(CoursePhoto).where(CoursePhoto.trip_id == trip_id))


def share_status(course):
    return {"confirmed_version": course.version if course else None,
            "published": bool(course and course.published)}


@app.get("/trips/{trip_id}/recommendation")
def recommendation_status(trip_id: str, db: Db, user: Account, response: Response):
    trip = owned_trip(db, user, trip_id)
    response.headers["Cache-Control"] = "private, no-store"
    return share_status(trip_recommendation(db, trip))


@app.put("/trips/{trip_id}/recommendation/confirmation")
def confirm_course(trip_id: str, data: CourseConfirmation, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    lock_trip(db, trip)
    db.refresh(trip, ["current_version"])
    if data.version != trip.current_version:
        raise HTTPException(409, "일정이 변경됐어요. 최신 코스를 다시 열어 주세요.")
    find_version(db, trip, data.version)
    course = trip_recommendation(db, trip)
    if course is None:
        course = CourseRecommendation(trip_id=trip.id, version=data.version, published=False)
        db.add(course)
    elif course.version != data.version:
        clear_photo_shares(db, trip.id)
        course.version = data.version
        course.published = False
        course.updated_at = timestamp()
    db.commit()
    return share_status(course)


@app.delete("/trips/{trip_id}/recommendation/confirmation")
def cancel_course_confirmation(trip_id: str, version: Annotated[int, Query(ge=1)], db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    lock_trip(db, trip)
    course = trip_recommendation(db, trip)
    if course is not None:
        if course.version != version:
            raise HTTPException(409, "코스 확정이 변경됐어요. 최신 코스를 다시 열어 주세요.")
        if course.published:
            raise HTTPException(409, "추천 안 함을 선택한 뒤 코스 확정을 취소해 주세요.")
        clear_photo_shares(db, trip.id)
        db.delete(course)
    db.commit()
    return share_status(None)


@app.put("/trips/{trip_id}/recommendation")
def publish_course(trip_id: str, data: CoursePublication, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    lock_trip(db, trip)
    course = trip_recommendation(db, trip)
    if course is None:
        raise HTTPException(409, "코스 전체를 먼저 확정해 주세요.")
    db.refresh(trip, ["current_version"])
    if data.published and (course.version != data.version or trip.current_version != data.version):
        raise HTTPException(409, "현재 코스를 먼저 확정해 주세요.")
    if not data.published:
        clear_photo_shares(db, trip.id)
    if course.published != data.published:
        course.published = data.published
        course.updated_at = timestamp()
    db.commit()
    return share_status(course)


@app.put("/trips/{trip_id}/memories/{memory_id}/sharing")
def publish_photo(trip_id: str, memory_id: UUID, data: PhotoPublication, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    lock_trip(db, trip)
    memory = db.get(TripMemory, (trip_id, memory_id.hex))
    if memory is None:
        raise HTTPException(404, "추억 사진을 찾을 수 없습니다.")
    selected = db.get(CoursePhoto, (trip_id, memory_id.hex))
    if data.shared:
        course = trip_recommendation(db, trip)
        db.refresh(trip, ["current_version"])
        if course is None or course.version != trip.current_version:
            raise HTTPException(409, "현재 코스 전체를 먼저 확정해 주세요.")
        if data.confirmed_version != course.version:
            raise HTTPException(409, "확정 코스가 바뀌었어요. 추억을 다시 열고 사진을 선택해 주세요.")
        if selected is None:
            db.add(CoursePhoto(trip_id=trip_id, memory_id=memory_id.hex))
    elif selected is not None:
        db.delete(selected)
    db.commit()
    return {"shared": data.shared}


@app.get("/recommendations")
def recommendations_feed(db: Db, user: Account, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    if not user.preferences:
        return {"has_style": False, "items": []}
    weighted = ((course_score(user, trip, preferences), course, trip, nickname)
                for course, trip, preferences, nickname in db.execute(
                    published_courses(user).execution_options(yield_per=100)))
    matches = nlargest(30, (entry for entry in weighted if entry[0] >= MIN_SIMILARITY),
                      key=lambda entry: (entry[0], entry[1].updated_at, entry[1].id))
    return {"has_style": True, "items": [
        course_preview(course, trip, nickname) for _, course, trip, nickname in matches
    ]}


@app.get("/recommendations/{recommendation_id}")
def recommendation_detail(recommendation_id: UUID, db: Db, user: Account, response: Response):
    entry = shared_course(db, user, recommendation_id.hex)
    course = public_course(db, *entry) if entry else None
    if course is None:
        raise HTTPException(404, "추천 코스를 찾을 수 없습니다.")
    response.headers["Cache-Control"] = "private, no-store"
    return course


@app.get("/recommendations/{recommendation_id}/photos/{memory_id}")
def recommended_photo(recommendation_id: UUID, memory_id: UUID, db: Db, user: Account):
    entry = shared_course(db, user, recommendation_id.hex)
    if entry:
        trip_id = entry[1].id
        photo = db.scalar(select(TripMemory.photo)
                          .join(CoursePhoto, (CoursePhoto.trip_id == TripMemory.trip_id)
                                & (CoursePhoto.memory_id == TripMemory.id))
                          .join(CourseRecommendation, CourseRecommendation.trip_id == TripMemory.trip_id)
                          .where(TripMemory.trip_id == trip_id, TripMemory.id == memory_id.hex,
                                 CourseRecommendation.id == recommendation_id.hex,
                                 CourseRecommendation.published.is_(True)))
        if photo is not None:
            try:
                return photo_response(normalize_memory_image(photo))
            except InvalidMemoryImage:
                pass
    raise HTTPException(404, "공유된 사진을 찾을 수 없습니다.")


class MemoryUpload(BaseModel):
    caption: str = Field(max_length=120)
    photo: str


@app.get("/memories")
def memories(db: Db, user: Account, response: Response,
             trip_id: str | None = None, offset: Annotated[int, Query(ge=0)] = 0):
    if trip_id is not None:
        owned_trip(db, user, trip_id)
    query = select(TripMemory.id, TripMemory.trip_id, TripMemory.caption, TripMemory.created_at,
                   Trip.conditions, CoursePhoto.memory_id.label("shared_id"),
                   CourseRecommendation.version.label("confirmed_version"),
                   CourseRecommendation.published.label("course_published"), Trip.current_version)
    query = (query.join(Trip, Trip.id == TripMemory.trip_id)
             .outerjoin(CoursePhoto, (CoursePhoto.trip_id == TripMemory.trip_id)
                        & (CoursePhoto.memory_id == TripMemory.id))
             .outerjoin(CourseRecommendation, CourseRecommendation.trip_id == TripMemory.trip_id)
             .where(Trip.user_id == user.id))
    if trip_id is not None:
        query = query.where(TripMemory.trip_id == trip_id)
    rows = db.execute(query.order_by(TripMemory.created_at.desc(), TripMemory.id.desc(), TripMemory.trip_id)
                      .offset(offset).limit(MEMORY_PAGE_SIZE + 1)).all()
    response.headers["Cache-Control"] = "private, no-store"
    return {"items": [
        {"id": row.id, "trip_id": row.trip_id, "caption": row.caption, "created_at": row.created_at,
         "shared": row.shared_id is not None, "course_published": bool(row.course_published),
         "share_version": row.confirmed_version if row.confirmed_version == row.current_version else None,
         "destination": row.conditions.get("destination", ""), "trip_date": row.conditions.get("start_date", "")}
        for row in rows[:MEMORY_PAGE_SIZE]
    ], "previous_offset": max(0, offset - MEMORY_PAGE_SIZE) if offset else None,
        "next_offset": offset + MEMORY_PAGE_SIZE if len(rows) > MEMORY_PAGE_SIZE else None}


@app.put("/trips/{trip_id}/memories/{memory_id}", status_code=204)
async def put_memory(trip_id: str, memory_id: UUID, request: Request, db: Db, user: Account):
    trip = await run_in_threadpool(owned_trip, db, user, trip_id)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_MEMORY_BODY_BYTES:
            raise HTTPException(413, "사진 용량이 너무 커요. 다른 사진을 선택해 주세요.")
        body.extend(chunk)
    try:
        upload = MemoryUpload.model_validate_json(body)
        photo = b64decode(upload.photo, validate=True)
    except (ValidationError, Base64Error, ValueError):
        raise HTTPException(422, "사진과 한 줄 일기를 확인해 주세요.") from None
    caption = " ".join(upload.caption.splitlines()).strip()
    if not caption or len(caption) > 120:
        raise HTTPException(422, "한 줄 일기를 입력해 주세요.")
    if len(photo) > MAX_MEMORY_PHOTO_BYTES:
        raise HTTPException(413, "사진 용량이 너무 커요. 다른 사진을 선택해 주세요.")
    try:
        clean_photo = await run_in_threadpool(normalize_memory_image, photo)
    except InvalidMemoryImage as failure:
        raise HTTPException(422, str(failure) + " 다른 사진을 선택해 주세요.") from None
    await run_in_threadpool(save_memory, db, trip, memory_id.hex, caption, clean_photo)
    return Response(status_code=204)


def save_memory(db, trip, memory_id, caption, photo):
    lock_trip(db, trip)
    memory = db.get(TripMemory, (trip.id, memory_id))
    if memory is None:
        db.add(TripMemory(trip_id=trip.id, id=memory_id, caption=caption, photo=photo))
    elif memory.caption != caption or memory.photo != photo:
        selected = db.get(CoursePhoto, (trip.id, memory_id))
        if selected is not None:
            db.delete(selected)
        memory.caption = caption
        memory.photo = photo
    db.commit()


@app.get("/trips/{trip_id}/memories/{memory_id}/photo")
def memory_photo(trip_id: str, memory_id: UUID, db: Db, user: Account):
    owned_trip(db, user, trip_id)
    memory = db.get(TripMemory, (trip_id, memory_id.hex))
    if memory is None:
        raise HTTPException(404, "추억 사진을 찾을 수 없습니다.")
    return photo_response(memory.photo)


def photo_response(photo):
    return Response(photo, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/trips/{trip_id}/versions")
def versions(trip_id: str, db: Db, user: Account):
    owned_trip(db, user, trip_id)
    rows = db.scalars(select(Version).where(Version.trip_id == trip_id).order_by(Version.number.desc()))
    return [version_summary(version) for version in rows]


@app.get("/trips/{trip_id}/versions/{number}")
def version_detail(trip_id: str, number: int, db: Db, user: Account):
    return version_json(find_version(db, owned_trip(db, user, trip_id), number))


@app.get("/trips/{trip_id}/versions/{number}/route-map")
def route_map(trip_id: str, number: int, day: date, response: Response, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    version = find_version(db, trip, number)
    selected = next((entry for entry in version.plan["days"] if entry["date"] == day.isoformat()), None)
    if selected is None:
        raise HTTPException(422, "여행 날짜를 선택해 주세요.")
    items = selected["items"]
    tools = Tools()
    segments = []
    for index, (previous, item) in enumerate(zip(items, items[1:]), start=1):
        mode = item["route"]["mode"]
        shape = tools.map_route(coords(previous["place"]), coords(item["place"]), mode)
        segments.append({"from": index, "to": index + 1, "mode": mode, **shape})
    response.headers["Cache-Control"] = "private, no-store"
    result = {"date": day.isoformat(), "segments": segments}
    javascript_key = os.getenv("KAKAO_MAP_JAVASCRIPT_KEY", "").strip()
    if javascript_key:
        result["kakao_map_javascript_key"] = javascript_key
    return result


@app.post("/trips/{trip_id}/versions/{number}/restore")
def restore(trip_id: str, number: int, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    target = find_version(db, trip, number)
    if trip.current_version == number:
        return version_json(target)
    version = save_version(db, trip, trip.current_version, target.plan, f"버전 {number} 복원")
    db.commit()
    return version_json(version)


@app.get("/trips/{trip_id}/weather")
def trip_weather(trip_id: str, day: date, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    c = Conditions.model_validate(trip.conditions)
    if not c.start_date <= day <= c.end_date:
        raise HTTPException(422, "여행 날짜를 선택해 주세요.")
    version = find_version(db, trip, trip.current_version)
    items = next((entry["items"] for entry in version.plan["days"]
                  if entry["date"] == day.isoformat()), [])
    if not items:
        raise HTTPException(422, "날씨를 조회할 장소가 없습니다.")
    place = items[0]["place"]
    return weather(day, place["lat"], place["lon"])


@app.post("/trips/{trip_id}/replan-drafts", status_code=201)
def create_draft(trip_id: str, data: ReplanRequest, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    current = find_version(db, trip, trip.current_version)
    try:
        updated, reason = replan(Conditions.model_validate(trip.conditions), current.plan, data, Tools())
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    lock_trip(db, trip)
    draft = Draft(trip_id=trip.id, base_version=current.number, reason=reason, plan=updated)
    db.add(draft)
    db.commit()
    return {"id": draft.id, "base_version": draft.base_version, "reason": draft.reason,
            "before": current.plan, "after": draft.plan}


@app.post("/trips/{trip_id}/items/{item_id}/replacement-drafts", status_code=201)
def create_replacement_draft(trip_id: str, item_id: str, data: ReplacementRequest, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    if trip.current_version != data.base_version:
        raise HTTPException(409, "일정이 변경되었습니다. 최신 일정을 열어 주세요.")
    current = find_version(db, trip, data.base_version)
    location = next(
        ((day_no, item_no) for day_no, day in enumerate(current.plan["days"])
         for item_no, item in enumerate(day["items"]) if item["id"] == item_id), None,
    )
    if location is None:
        raise HTTPException(404, "일정 항목을 찾을 수 없습니다.")
    day_no, item_no = location
    original = current.plan["days"][day_no]["items"][item_no]
    try:
        updated, candidate = replace_course_visit(
            Conditions.model_validate(trip.conditions), current.plan, day_no, item_no, data.excluded_place_ids, Tools(),
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    reason = f'장소 변경 · {original["place"]["name"]} → {candidate["place"]["name"]}'[:500]
    lock_trip(db, trip)
    draft = Draft(trip_id=trip.id, base_version=current.number, reason=reason, plan=updated)
    db.add(draft)
    db.commit()
    return {"id": draft.id, "base_version": draft.base_version, "original": original, "candidate": candidate,
            "day_total": updated["days"][day_no]["total"]}


@app.post("/trips/{trip_id}/replan-drafts/{draft_id}/confirm")
def confirm_draft(trip_id: str, draft_id: str, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    draft = db.get(Draft, draft_id)
    if not draft or draft.trip_id != trip_id:
        raise HTTPException(404, "변경안을 찾을 수 없습니다.")
    if draft.confirmed_version:
        return version_json(find_version(db, trip, draft.confirmed_version))
    version = save_version(db, trip, draft.base_version, draft.plan, draft.reason)
    draft.confirmed_version = version.number
    db.commit()
    return version_json(version)


@app.patch("/trips/{trip_id}/items/{item_id}")
def update_item(trip_id: str, item_id: str, data: ItemUpdate, db: Db, user: Account):
    trip = owned_trip(db, user, trip_id)
    if trip.current_version != data.base_version:
        raise HTTPException(409, "일정이 변경되었습니다. 최신 일정을 열어 주세요.")
    current = find_version(db, trip, data.base_version)
    plan = deepcopy(current.plan)
    item = next((i for day in plan["days"] for i in day["items"] if i["id"] == item_id), None)
    if item is None:
        raise HTTPException(404, "일정 항목을 찾을 수 없습니다.")
    if (item["completed"], item["locked"]) == (data.completed, data.locked):
        return version_json(current)
    item.update(completed=data.completed, locked=data.locked)
    version = save_version(db, trip, current.number, plan, "방문 완료·고정 상태 변경")
    db.commit()
    return version_json(version)
