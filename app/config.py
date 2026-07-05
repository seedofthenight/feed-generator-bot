from dataclasses import dataclass
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()


def _parse_admin_ids(raw: str) -> set[int]:
    result: set[int] = set()
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            result.add(int(part))
    return result


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "да", "on"}


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: set[int]
    db_path: Path
    export_dir: Path

    # Security / anti-spam limits
    max_messages_per_minute: int
    max_callbacks_per_minute: int
    callback_cooldown_seconds: float
    max_import_file_mb: int
    max_import_rows: int
    max_products_list_limit: int

    # Background task queue
    queue_workers: int
    max_user_pending_jobs: int

    # Support / manual payment
    support_username: str
    kaspi_payment_text: str
    payment_days_default: int
    allow_public_users: bool

    # Product / catalog behavior
    bot_username: str
    validation_warn_optional_fields: bool
    export_cleanup_days: int


settings = Settings(
    bot_token=os.getenv("BOT_TOKEN", ""),
    admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
    db_path=Path(os.getenv("DB_PATH", "data/bot.db")),
    export_dir=Path(os.getenv("EXPORT_DIR", "exports")),

    max_messages_per_minute=_int_env("MAX_MESSAGES_PER_MINUTE", 30),
    max_callbacks_per_minute=_int_env("MAX_CALLBACKS_PER_MINUTE", 45),
    callback_cooldown_seconds=float(os.getenv("CALLBACK_COOLDOWN_SECONDS", "0.7")),
    max_import_file_mb=_int_env("MAX_IMPORT_FILE_MB", 8),
    max_import_rows=_int_env("MAX_IMPORT_ROWS", 5000),
    max_products_list_limit=_int_env("MAX_PRODUCTS_LIST_LIMIT", 50),
    queue_workers=_int_env("QUEUE_WORKERS", 2),
    max_user_pending_jobs=_int_env("MAX_USER_PENDING_JOBS", 5),
    support_username=os.getenv("SUPPORT_USERNAME", ""),
    kaspi_payment_text=os.getenv("KASPI_PAYMENT_TEXT", "Оплата пока вручную через Kaspi. Укажите здесь свой номер Kaspi/реквизиты в .env."),
    payment_days_default=_int_env("PAYMENT_DAYS_DEFAULT", 30),
    allow_public_users=_bool_env("ALLOW_PUBLIC_USERS", True),
    bot_username=os.getenv("BOT_USERNAME", "CatalogFeedBot").strip().lstrip("@"),
    validation_warn_optional_fields=_bool_env("VALIDATION_WARN_OPTIONAL_FIELDS", False),
    export_cleanup_days=_int_env("EXPORT_CLEANUP_DAYS", 7),
)

settings.db_path.parent.mkdir(parents=True, exist_ok=True)
settings.export_dir.mkdir(parents=True, exist_ok=True)

if not settings.bot_token:
    raise RuntimeError("BOT_TOKEN не указан в .env")
