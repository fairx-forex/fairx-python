"""FairX API Client"""

from __future__ import annotations

from warnings import warn

from niquests import Session as NiquestsSession

from fairx import convert, stripe as fairx_stripe
from fairx._optim_operations import OptimOperations
from fairx._stripe_operations import StripeOperations
from fairx.config import Settings


class Client:
    """FairX API Client"""

    settings: Settings
    http_client: NiquestsSession

    convert = convert.amount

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
