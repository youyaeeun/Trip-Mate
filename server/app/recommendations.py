from sqlalchemy import select

from .db import CoursePhoto, CourseRecommendation, Trip, TripMemory, User, UserProfile, Version


MIN_SIMILARITY = 0.6


def similarity(preferences, candidate):
    points = total = 0
    interests = set(preferences.get("interests") or [])
    offered = set(candidate.get("interests") or [])
    if interests and offered:
        total += 4
        points += 4 * len(interests & offered) / len(interests | offered)
    for key in ("pace", "movement"):
        if preferences.get(key) and candidate.get(key):
            total += 2
            points += 2 * (preferences[key] == candidate[key])
    walk = preferences.get("walk_limit")
    other_walk = candidate.get("walk_limit")
    if walk and other_walk:
        total += 1
        points += min(walk, other_walk) / max(walk, other_walk)
    return points / total if total else 0


def published_courses(viewer):
    return (select(CourseRecommendation, Trip, User.preferences, UserProfile.nickname)
            .join(Trip, CourseRecommendation.trip_id == Trip.id)
            .join(User, User.id == Trip.user_id)
            .outerjoin(UserProfile, UserProfile.user_id == User.id)
            .where(CourseRecommendation.published.is_(True), Trip.user_id != viewer.id))


def course_score(viewer, trip, author_preferences):
    return similarity(viewer.preferences, {**trip.conditions, **author_preferences})


def shared_course(db, viewer, recommendation_id):
    row = db.execute(published_courses(viewer).where(CourseRecommendation.id == recommendation_id)).one_or_none()
    if row is None or course_score(viewer, row[1], row[2]) < MIN_SIMILARITY:
        return None
    return row[0], row[1], row[3]


def course_preview(recommendation, trip, nickname):
    return {"id": recommendation.id, "destination": trip.conditions.get("destination", "여행"),
            "nickname": nickname or "여행자"}


def public_course(db, recommendation, trip, nickname):
    version = db.scalar(select(Version).where(
        Version.trip_id == trip.id, Version.number == recommendation.version,
    ))
    if version is None:
        return None
    days = []
    for day in version.plan.get("days", []):
        visits = []
        for item in day.get("items", []):
            place = item.get("place", {})
            if place.get("category") in {"food", "cafe", "sight"} and place.get("name"):
                visits.append({"name": place["name"], "category": place["category"]})
        days.append({"visits": visits})
    photos = db.execute(select(TripMemory.id, TripMemory.caption)
                        .join(CoursePhoto, (CoursePhoto.trip_id == TripMemory.trip_id)
                              & (CoursePhoto.memory_id == TripMemory.id))
                        .where(TripMemory.trip_id == trip.id)
                        .order_by(TripMemory.created_at.desc(), TripMemory.id)).all()
    return {**course_preview(recommendation, trip, nickname), "days": days,
            "photos": [{"id": photo.id, "caption": photo.caption} for photo in photos]}
