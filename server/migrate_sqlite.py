"""Copy existing SQLite records into an empty PostgreSQL database atomically."""
from pathlib import Path
import argparse
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, select, func, inspect

from app.db import Base


def migrate(source: Path, target_url: str):
    if not source.is_file():
        raise ValueError("기존 SQLite 파일을 찾을 수 없습니다.")
    source_engine = create_engine("sqlite:///" + source.resolve().as_posix())
    target_engine = create_engine(target_url)
    try:
        if target_engine.dialect.name != "postgresql":
            raise ValueError("대상 DATABASE_URL은 PostgreSQL이어야 합니다.")
        with source_engine.connect() as original, target_engine.begin() as target:
            Base.metadata.create_all(target)
            for table in Base.metadata.sorted_tables:
                if target.scalar(select(func.count()).select_from(table)):
                    raise ValueError("대상 DB에 데이터가 있습니다. 빈 DB를 지정해 주세요.")
            counts = {}
            source_tables = set(inspect(original).get_table_names())
            for table in Base.metadata.sorted_tables:
                if table.name in {"trip_memories", "course_recommendations", "course_photos", "user_profiles"} and table.name not in source_tables:
                    counts[table.name] = 0
                    continue
                rows = original.execute(select(table)).mappings().all()
                if rows:
                    target.execute(table.insert(), [dict(row) for row in rows])
                counts[table.name] = len(rows)
                if target.scalar(select(func.count()).select_from(table)) != len(rows):
                    raise ValueError("이관 건수가 일치하지 않습니다.")
        return counts
    finally:
        source_engine.dispose()
        target_engine.dispose()


if __name__ == "__main__":
    load_dotenv(Path(__file__).parent / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).parent / "tripmate.db")
    args = parser.parse_args()
    url = os.getenv("DATABASE_URL")
    if not url:
        parser.error("server/.env에 PostgreSQL DATABASE_URL을 설정해 주세요.")
    print(migrate(args.source, url))
