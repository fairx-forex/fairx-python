"""FairX API Client"""

from __future__ import annotations

from typing import TYPE_CHECKING
from warnings import warn

from niquests import HTTPError
from niquests import Session as NiquestsSession
from niquests import codes as status_codes

from fairx import exceptions
from fairx.config import Settings
from fairx.models import (
    ConvertErrorResponse,
    ConvertResponse,
    CurrencyResolutionStrategy,
    SameCurrencyPolicy,
)

try:
    import stripe

    from fairx import stripe as stripe_module
except ImportError:
    _has_stripe = False
else:
    _has_stripe = True

if TYPE_CHECKING:
    from pydantic.types import PositiveFloat


class Client:
    """FairX API Client"""

    settings: Settings
    http_client: NiquestsSession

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
            if not _has_stripe:
                warn(
                    ImportWarning(
                        'Stripe API key provided but package is not installed'
                    ),
                    category=ImportWarning,
                    stacklevel=2,
                )
            settings_bundle['stripe_api_key'] = stripe_api_key

        self.settings = Settings.model_validate(settings_bundle)

        if not self.settings.stripe_api_key and _has_stripe:
            warn(
                'Stripe API key not provided but package is installed',
                category=ImportWarning,
                stacklevel=2,
            )

        self.http_client = NiquestsSession(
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
            f'/v1/convert/{source_country}/{amount}/{target_country}',
        )
        try:
            response.raise_for_status()
            return ConvertResponse.model_validate(response.json())
        except HTTPError as e:
            if e.response is None:
                raise
            error_response = ConvertErrorResponse.model_validate(
                e.response.json()
            )
            status = e.response.status_code

            if status == status_codes.unauthorized:
                if error_response.error == 'Missing API key':
                    raise exceptions.MissingApiKeyError from e
                if error_response.error == 'Invalid API key':
                    raise exceptions.InvalidApiKeyError from e
            if status == status_codes.payment_required:
                raise exceptions.ExpiredApiKeyError from e
            if status == status_codes.too_many_requests:
                raise exceptions.RateLimitExceededError from e
            if status == status_codes.unprocessable_entity:
                raise exceptions.InvalidAmountError from e
            if status == status_codes.not_found:
                if error_response.error == 'Source country not found':
                    raise exceptions.InvalidSourceCountryError from e
                if error_response.error == 'Target country not found':
                    raise exceptions.InvalidTargetCountryError from e

            raise

    if _has_stripe:

        def stripe_update_multicurrency_prices(  # noqa: PLR0913
            self,
            price_id: str,
            new_amount: float,
            source_country: str,
            target_countries: set[str],
            currency_resolution_strategy: CurrencyResolutionStrategy = 'population_weighted_mean',  # noqa: E501
            same_currency_policy: SameCurrencyPolicy = 'preserve_source',
        ) -> None:
            """Self wrapper for stripe update"""
            stripe_module.update_multicurrency_prices(
                client=self,
                price_id=price_id,
                new_amount=new_amount,
                source_country=source_country,
                target_countries=target_countries,
                currency_resolution_strategy=currency_resolution_strategy,
                same_currency_policy=same_currency_policy,
            )
