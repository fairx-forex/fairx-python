"""Load configuration from environment variables"""

from __future__ import annotations

from pydantic import AnyHttpUrl
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """SDK Configuration"""

    fairx_url: AnyHttpUrl = AnyHttpUrl('https://api.fairx.forex')
    fairx_api_key: str

    stripe_api_key: str | None = None
