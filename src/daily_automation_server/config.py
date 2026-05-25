from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ServerSettings:
    runtime_dir: Path
    database_path: Path
    token_secret: str
    access_token_minutes: int = 60 * 24

    @classmethod
    def load(cls) -> "ServerSettings":
        runtime_dir = Path(os.environ.get("DAILY_AUTOMATION_RUNTIME_DIR", project_root() / "runtime_local"))
        server_dir = runtime_dir / "server"
        server_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            runtime_dir=runtime_dir,
            database_path=Path(os.environ.get("DAILY_AUTOMATION_DATABASE", server_dir / "server.db")),
            token_secret=os.environ.get("DAILY_AUTOMATION_TOKEN_SECRET", "daily-automation-dev-secret"),
            access_token_minutes=int(os.environ.get("DAILY_AUTOMATION_ACCESS_TOKEN_MINUTES", "1440")),
        )


settings = ServerSettings.load()

