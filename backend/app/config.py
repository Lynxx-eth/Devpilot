"""Runtime configuration. Values come from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_prefix="DEVPILOT_", extra="ignore")

    # Used to sign session cookies and derive the key that encrypts stored secrets.
    # Must be set to a long random value before real use; a dev default keeps local start-up simple.
    secret_key: str = "dev-only-change-me-dev-only-change-me"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'devpilot.db').as_posix()}"
    frontend_origin: str = "http://localhost:3000"
    # The browser reaches the API through the Next.js proxy, so OAuth callbacks use the frontend origin.
    backend_public_url: str = "http://localhost:3000"
    # When set (recommended for any public deployment), creating the owner account requires this code.
    setup_code: str = ""
    # Lets the owner reset a forgotten password from the sign-in page. Falls back to setup_code when empty.
    reset_code: str = ""
    session_hours: int = 12
    cookie_secure: bool = False
    run_scheduler: bool = True
    # Website research guard: refuse to fetch private/internal addresses.
    allow_private_fetch: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
