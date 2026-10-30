"""Runtime configuration for 溯源 SourceTrail.

All settings come from environment variables so the same image works in
Docker, on a reviewer laptop, and in the local development loop.  A ``.env``
file next to the ``qoder`` directory is loaded when present; real environment
variables always win.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


APP_DIR = Path(__file__).resolve().parent
QODER_DIR = APP_DIR.parent
REPO_DIR = QODER_DIR.parent

_load_dotenv(QODER_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    app_name: str = "溯源 SourceTrail"
    app_port: int = _int("APP_PORT", 8080)

    seekdb_mode: str = os.getenv("SEEKDB_MODE", "embedded").strip().lower()
    seekdb_embedded_path: Path = Path(
        os.getenv("SEEKDB_EMBEDDED_PATH", str(QODER_DIR / "data" / "seekdb"))
    )
    seekdb_host: str = os.getenv("SEEKDB_HOST", "127.0.0.1")
    seekdb_port: int = _int("SEEKDB_PORT", 2881)
    seekdb_user: str = os.getenv("SEEKDB_USER", "root")
    seekdb_password: str = os.getenv("SEEKDB_PASSWORD", "")
    seekdb_database: str = os.getenv("SEEKDB_DATABASE", "suyuan")

    powercontext_url: str = os.getenv("POWERCONTEXT_URL", "http://127.0.0.1:8001").rstrip("/")
    powercontext_timeout: float = float(os.getenv("POWERCONTEXT_TIMEOUT", "8"))
    powercontext_scope_title: str = os.getenv("POWERCONTEXT_SCOPE_TITLE", "溯源 · 个人学习空间")

    embedding_dim: int = _int("EMBEDDING_DIM", 1024)
    embedding_api_base: str = os.getenv("EMBEDDING_API_BASE", "").rstrip("/")
    embedding_api_key: str = os.getenv("EMBEDDING_API_KEY", "")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "")

    llm_api_base: str = os.getenv("LLM_API_BASE", "").rstrip("/")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "")

    auto_seed: bool = _bool("AUTO_SEED", True)
    sample_dir: Path = field(default_factory=lambda: QODER_DIR / "sample-data")

    @property
    def seekdb_available(self) -> bool:
        return bool(self.seekdb_host)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_base and self.llm_model)

    @property
    def semantic_embedding_enabled(self) -> bool:
        return bool(self.embedding_api_base and self.embedding_model)


settings = Settings()