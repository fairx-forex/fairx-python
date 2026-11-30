"""FairX API Client"""

from __future__ import annotations

from math import isfinite
from typing import TYPE_CHECKING
from warnings import warn

from niquests import Session as NiquestsSession

from fairx import exceptions, stripe as fairx_stripe
from fairx._http import check_convert_response
from fairx._optim_operations import OptimOperations
from fairx._stripe_operations import StripeOperations
from fairx.config import Settings
from fairx.models import ConvertResponse

MAX_CONVERT_AMOUNT = 10**12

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
            settings_bundle['stripe_api_key'] = stripe_api_key

        self.settings = Settings.model_validate(settings_bundle)

        stripe_issue = fairx_stripe.dependency_issue
        if self.settings.stripe_api_key and stripe_issue:
            warn(
                f"{stripe_issue}. Install 'fairx[stripe]' to use the "
                'configured Stripe API key.',
                category=RuntimeWarning,
                stacklevel=2,
            )
        elif (
            not self.settings.stripe_api_key
            and fairx_stripe.dependency_issue is None
        ):
            warn(
                'Stripe API key not provided but package is installed',
                category=ImportWarning,
                stacklevel=2,
            )

        if stripe_issue is None:
            self.stripe = StripeOperations(self)

        self.http_client = NiquestsSession(
            base_url=str(self.settings.fairx_url),
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )

        self.optim = OptimOperations(self)

    def convert(
        self,
        source_country: str,
        target_country: str,
        amount: PositiveFloat,
    ) -> ConvertResponse:
        """Convert currency from source to target country"""
        if amount <= 0:
            msg = 'Amount must be positive'
            raise exceptions.InvalidAmountError(msg)
        if (
            isinstance(amount, bool)
            or amount > MAX_CONVERT_AMOUNT
            or not isfinite(amount)
        ):
            msg = 'Amount must be finite and at most 10^12 source major units'
            raise exceptions.InvalidAmountError(msg)
        response = self.http_client.get(
            f'/v1/convert/{source_country}/{amount}/{target_country}',
        )
        check_convert_response(response)
        return ConvertResponse.model_validate(response.json())
