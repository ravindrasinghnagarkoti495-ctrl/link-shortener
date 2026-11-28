import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Settings:
    # Where the SQLite file lives. ":memory:" is handy for tests.
    database_path: str = "data/links.db"
    # Public address used in short links, e.g. "https://sho.rt". When empty the address
    # the request came in on is used, which is what you want locally.
    public_base_url: Optional[str] = None
    # How many links one IP can create per minute.
    create_limit_per_minute: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=os.environ.get("DATABASE_PATH", cls.database_path),
            public_base_url=os.environ.get("PUBLIC_BASE_URL") or None,
            create_limit_per_minute=int(os.environ.get("CREATE_LIMIT_PER_MINUTE", cls.create_limit_per_minute)),
        )
