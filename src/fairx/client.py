"""FairX API Client"""

from __future__ import annotations

from typing import TYPE_CHECKING

from httpx import Client as HTTPXClient
from httpx import HTTPStatusError
from httpx import codes as status_codes

from fairx import exceptions
from fairx.config import Settings
from fairx.models import ConvertErrorResponse, ConvertResponse

if TYPE_CHECKING:
    from pydantic.types import PositiveFloat


class Client:
    """FairX API Client"""

    settings: Settings
    http_client: HTTPXClient

    def __init__(
        self,
        api_key: str | None = None,
        stripe_api_key: str | None = None,
    ) -> None:
        """Prepare HTTP client and settings"""
        settings_bundle: dict[str, str] = {}
        if api_key:
            settings_bundle['fairx_api_key'] = api_key
        if stripe_api_key:
            settings_bundle['stripe_api_key'] = stripe_api_key

        self.settings = Settings.model_validate(settings_bundle)
        self.http_client = HTTPXClient(
            base_url=str(self.settings.fairx_url),
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )

    def convert(  # noqa: C901
        self,
        source_country: str,
        target_country: str,
        amount: PositiveFloat,
    ) -> ConvertResponse:
        """Convert currency from source to target country"""
        if amount <= 0:
            msg = 'Amount must be positive'
            raise exceptions.InvalidAmountError(msg)
        response = self.http_client.get(
            f'/api/v1/convert/{source_country}/{amount}/{target_country}',
        )
        try:
            response.raise_for_status()
            return ConvertResponse.model_validate(response.json())
        except HTTPStatusError as e:
            error_response = ConvertErrorResponse.model_validate(
                e.response.json()
            )
            status = e.response.status_code

            if status == status_codes.UNAUTHORIZED:
                if error_response.error == 'Missing API key':
                    raise exceptions.MissingApiKeyError from e
                if error_response.error == 'Invalid API key':
                    raise exceptions.InvalidApiKeyError from e
            if status == status_codes.PAYMENT_REQUIRED:
                raise exceptions.ExpiredApiKeyError from e
            if status == status_codes.TOO_MANY_REQUESTS:
                raise exceptions.RateLimitExceededError from e
            if status == status_codes.UNPROCESSABLE_ENTITY:
                raise exceptions.InvalidAmountError from e
            if status == status_codes.NOT_FOUND:
                if error_response.error == 'Source country not found':
                    raise exceptions.InvalidSourceCountryError from e
                if error_response.error == 'Target country not found':
                    raise exceptions.InvalidTargetCountryError from e

            raise
