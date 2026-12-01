"""
TraceIQ Configuration Module.

Handles configuration loading from environment variables and .env files,
supporting discovery from workspace root and the PDF qna Assistant directory.
"""

import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

_ENV_LOADED = False


def load_traceiq_env() -> None:
    """Load environment variables from root and app .env files if not already loaded."""
    global _ENV_LOADED
    if _ENV_LOADED:
        return

    # Workspace root (where traceiq/ resides)
    workspace_root = Path(__file__).resolve().parent.parent
    root_env = workspace_root / ".env"
    if root_env.is_file():
        load_dotenv(dotenv_path=root_env, override=False)

    # App-specific .env in PDF qna Assistant
    app_env = workspace_root / "PDF qna Assistant" / ".env"
    if app_env.is_file():
        load_dotenv(dotenv_path=app_env, override=False)

    _ENV_LOADED = True


class TraceIQConfig:
    """Configuration class for TraceIQ observability settings."""

    def __init__(self) -> None:
        load_traceiq_env()
        self.public_key: Optional[str] = os.getenv("LANGFUSE_PUBLIC_KEY")
        self.secret_key: Optional[str] = os.getenv("LANGFUSE_SECRET_KEY")
        self.host: str = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
        self.environment: str = os.getenv("LANGFUSE_ENVIRONMENT", os.getenv("TRACEIQ_ENV", "development"))
        self.project_name: str = os.getenv("TRACEIQ_PROJECT_NAME", "pdf-qna-assistant")
        self.database_url: Optional[str] = os.getenv("TRACEIQ_DATABASE_URL")
        self.daily_budget_usd: float = float(os.getenv("TRACEIQ_DAILY_BUDGET_USD", "10.0"))
        self.server_url: str = os.getenv("TRACEIQ_SERVER_URL", "http://127.0.0.1:8001").rstrip("/")
        self.http_timeout: float = float(os.getenv("TRACEIQ_HTTP_TIMEOUT", "2.0"))
        self.debug: bool = os.getenv("TRACEIQ_DEBUG", "false").lower() in ("1", "true", "yes")

    @property
    def is_enabled(self) -> bool:
        """Check if Langfuse credentials are configured."""
        return bool(self.public_key and self.secret_key)

    def __repr__(self) -> str:
        status = "enabled" if self.is_enabled else "disabled (safe no-op)"
        return f"<TraceIQConfig status={status} host={self.host} env={self.environment}>"


_CONFIG_INSTANCE: Optional[TraceIQConfig] = None


def get_config() -> TraceIQConfig:
    """Get the active TraceIQ configuration instance."""
    global _CONFIG_INSTANCE
    if _CONFIG_INSTANCE is None:
        _CONFIG_INSTANCE = TraceIQConfig()
    return _CONFIG_INSTANCE


def is_langfuse_enabled() -> bool:
    """Return True if Langfuse is configured with valid keys."""
    return get_config().is_enabled
