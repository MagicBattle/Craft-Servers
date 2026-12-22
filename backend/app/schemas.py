from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings


class WorldCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9 _'-]+$")
    version: str = Field(default=settings.default_version, pattern=r"^\d+\.\d+(\.\d+)?$")
    mode: Literal["survival", "creative", "adventure"] = "survival"
    difficulty: Literal["peaceful", "easy", "normal", "hard"] = "normal"
    memory_mb: int = Field(default=2048, ge=1024, le=8192)


class WorldOut(BaseModel):
    id: int
    name: str
    version: str
    mode: str
    difficulty: str
    memory_mb: int
    address: str
    status: str


class BackupOut(BaseModel):
    name: str
    kind: str
    created_at: datetime
    size_bytes: int


class SampleOut(BaseModel):
    taken_at: datetime
    cpu_percent: float
    memory_mb: float
    players: int | None


class HealthOut(BaseModel):
    auto_stop_minutes: int
    # only set while it's online with nobody on
    stops_in_seconds: int | None
    memory_limit_mb: int
    samples: list[SampleOut]


class Command(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # one line only, no control characters, and not just a slash
    command: str = Field(min_length=1, max_length=256, pattern=r"^/?[^/\x00-\x1f\x7f][^\x00-\x1f\x7f]*$")


class CommandOut(BaseModel):
    output: str


class PlayerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # the only things allowed in a minecraft name, so nothing extra gets into the command
    name: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_]+$")


class ShareOut(BaseModel):
    # None when it isn't shared
    address: str | None
    # who can join. None when the world isn't up, because only minecraft knows
    players: list[str] | None


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class NewAccount(LoginIn):
    model_config = ConfigDict(str_strip_whitespace=True)

    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    password: str = Field(min_length=8, max_length=128)


class AccountOut(BaseModel):
    # true until the first account is made, then signup is closed for good
    setup_needed: bool
    # None when this browser isn't logged in
    username: str | None
