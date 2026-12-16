from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.config import settings

engine = create_engine(settings.database_url)


class Base(DeclarativeBase):
    pass


class World(Base):
    __tablename__ = "worlds"
    # autoincrement so a deleted world's id (and its docker volume name) never gets reused
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    version: Mapped[str]
    mode: Mapped[str]
    difficulty: Mapped[str]
    memory_mb: Mapped[int]
    port: Mapped[int] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))


class Sample(Base):
    """How busy a running world was at one moment. Only the last hour is kept."""

    __tablename__ = "samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    world_id: Mapped[int] = mapped_column(index=True)
    taken_at: Mapped[datetime] = mapped_column(index=True)
    cpu_percent: Mapped[float]
    memory_mb: Mapped[float]
    # None when the server didn't answer, which isn't the same as 0 players
    players: Mapped[int | None]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    # never the password itself, see auth.hash_password
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))


class Login(Base):
    """One logged in browser. The cookie holds a random token and this holds its hash."""

    __tablename__ = "logins"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(index=True)
    expires_at: Mapped[datetime]


def get_db():
    with Session(engine) as db:
        yield db
