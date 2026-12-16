from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import os

from dotenv import load_dotenv
from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Integer, JSON, LargeBinary, String, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

SERVER_DIR = Path(__file__).resolve().parents[1]
load_dotenv(SERVER_DIR / ".env")
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(SERVER_DIR / 'tripmate.db').as_posix()}"
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def new_id() -> str:
    return uuid4().hex


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password: Mapped[str] = mapped_column(String(200))
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)


class UserProfile(Base):
    __tablename__ = "user_profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    nickname: Mapped[str] = mapped_column(String(20))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[int] = mapped_column()


class Trip(Base):
    __tablename__ = "trips"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    conditions: Mapped[dict] = mapped_column(JSON)
    current_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class TripMemory(Base):
    __tablename__ = "trip_memories"
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    caption: Mapped[str] = mapped_column(String(120))
    photo: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("trip_id", "number"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    number: Mapped[int] = mapped_column()
    reason: Mapped[str] = mapped_column(String(500))
    plan: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class CourseRecommendation(Base):
    __tablename__ = "course_recommendations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), unique=True)
    version: Mapped[int] = mapped_column(Integer)
    published: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class CoursePhoto(Base):
    __tablename__ = "course_photos"
    __table_args__ = (ForeignKeyConstraint(
        ["trip_id", "memory_id"], ["trip_memories.trip_id", "trip_memories.id"],
    ),)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), primary_key=True)
    memory_id: Mapped[str] = mapped_column(String(32), primary_key=True)


class Draft(Base):
    __tablename__ = "drafts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    base_version: Mapped[int] = mapped_column()
    reason: Mapped[str] = mapped_column(String(500))
    plan: Mapped[dict] = mapped_column(JSON)
    confirmed_version: Mapped[int | None] = mapped_column(Integer)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"), index=True)
    stage: Mapped[str] = mapped_column(String(40), default="queued")
    error: Mapped[str | None] = mapped_column(String(1000))
    tool_calls: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
