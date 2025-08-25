"""FairX API Client"""

from __future__ import annotations

from httpx import Client as HTTPXClient

from fairx.config import Settings
from fairx.models import ConvertResponse


class Client:
    """FairX API Client"""

    def __init__(self, api_key: str | None = None) -> None:
        """Prepare HTTP client and settings"""
        self.settings = (
            Settings(fairx_api_key=api_key) if api_key else Settings()
        )
        self.http_client = HTTPXClient(
            base_url='https://api.fairx.com',
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )

    def convert(
        self,
        source_country: str,
        target_country: str,
        amount: float,
    ) -> ConvertResponse:
        """Convert currency from source to target country"""
        response = self.http_client.get(
            f'/api/v1/convert/{source_country}/{amount}/{target_country}',
        )
        response.raise_for_status()
        return ConvertResponse.model_validate(response.json())
