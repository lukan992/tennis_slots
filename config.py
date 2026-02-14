from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

TARGET_SERVICE_NAME = "Аренда корта"
SERVICE_ID = "4c590be8-284a-11ed-e888-0050568369e4"
CLUB_ID = "575773d6-2845-11ed-168d-0050568369e4"

ROOM_ID_TO_COURT: dict[str, int] = {
    "dac0a5e8-2846-11ed-168d-0050568369e4": 1,
    "def72b14-2846-11ed-168d-0050568369e4": 2,
    "e2944ad6-2846-11ed-168d-0050568369e4": 3,
    "e6279414-2846-11ed-168d-0050568369e4": 4,
    "e9d25cc0-2846-11ed-168d-0050568369e4": 5,
}

SNAPSHOT_KEY = "global_snapshot"
ALL_DAYS_MASK = (1 << 7) - 1
WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

DEFAULT_API_ENDPOINT = "https://reservi.ru/api-fit1c/json/v2/"
DEFAULT_WIDGET_CONFIG_URL = "https://reservi.ru/widget-fit1c.v2/js/config.js"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(slots=True, frozen=True)
class Settings:
    bot_token: str
    check_interval_minutes: int
    target_url: str
    block_id: str
    db_path: Path
    use_playwright_fallback: bool
    lookahead_weeks: int
    request_timeout_seconds: int = 45
    notify_parallelism: int = 20
    api_endpoint: str = DEFAULT_API_ENDPOINT

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()

        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise ValueError("BOT_TOKEN is required")

        interval = int(os.getenv("CHECK_INTERVAL_MINUTES", "15"))
        if interval <= 0:
            raise ValueError("CHECK_INTERVAL_MINUTES must be a positive integer")
        lookahead_weeks = int(os.getenv("LOOKAHEAD_WEEKS", "12"))
        if lookahead_weeks <= 0:
            raise ValueError("LOOKAHEAD_WEEKS must be a positive integer")

        return cls(
            bot_token=token,
            check_interval_minutes=interval,
            target_url=os.getenv("TARGET_URL", "https://tsaritsyno.tennis-wegym.ru").strip(),
            block_id=os.getenv("BLOCK_ID", "rec507961456").strip(),
            db_path=Path(os.getenv("DB_PATH", "./data/db.sqlite3")).expanduser(),
            use_playwright_fallback=_env_bool("USE_PLAYWRIGHT_FALLBACK", True),
            lookahead_weeks=lookahead_weeks,
        )
