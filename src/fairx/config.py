"""Load configuration from environment variables"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic_settings import BaseSettings

if TYPE_CHECKING:
    from pydantic import AnyHttpUrl


class Settings(BaseSettings):
    """SDK Configuration"""

    fairx_url: AnyHttpUrl = 'https://api.fairx.forex'
    fairx_api_key: str

    stripe_api_key: str | None = None
