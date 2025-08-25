"""FairX API Client"""

from __future__ import annotations

from fairx.config import Settings


class Client:
    """FairX API Client"""

    def __init__(self, api_key: str | None = None) -> None:
        """Parse argument config into settings, overriding env vars"""
        self.settings = (
            Settings(fairx_api_key=api_key) if api_key else Settings()
        )
