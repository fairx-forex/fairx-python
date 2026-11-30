"""FairX API Client"""

from __future__ import annotations

from warnings import warn

from niquests import Session as NiquestsSession

from fairx import convert, exceptions, optim, stripe
from fairx.config import Settings


class Client:
    """FairX API Client"""

    settings: Settings
    http_client: NiquestsSession

    convert_amount = convert.amount
    optim_create_product = optim.create_product
    optim_list_products_page = optim.list_products_page
    optim_list_products = optim.list_products
    optim_get_product = optim.get_product
    optim_update_product = optim.update_product
    optim_delete_product = optim.delete_product
    optim_create_historical_price = optim.create_historical_price
    optim_list_historical_prices_page = optim.list_historical_prices_page
    optim_list_historical_prices = optim.list_historical_prices
    optim_get_historical_price = optim.get_historical_price
    optim_update_historical_price = optim.update_historical_price
    optim_delete_historical_price = optim.delete_historical_price
    optim_list_recommendations_page = optim.list_recommendations_page
    optim_get_recommendations = optim.get_recommendations
    optim_get_recommendation = optim.get_recommendation
    optim_get_recommendations_for_countries = (
        optim.get_recommendations_for_countries
    )
    optim_record_published_prices = optim.record_published_prices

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

        self.http_client = NiquestsSession(
            base_url=str(self.settings.fairx_url),
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )
        self.convert = convert.ConvertOperations(self)
        self.optim = optim.OptimOperations(self)

        if stripe.dependency_issue is not None:
            if self.settings.stripe_api_key:
                warn(
                    f"{stripe.dependency_issue}. Install 'fairx[stripe]' to "
                    'use the configured Stripe API key.',
                    category=RuntimeWarning,
                    stacklevel=2,
                )
            return

        transport = None
        if self.settings.stripe_api_key:
            try:
                transport = stripe.create_http_transport()
            except exceptions.StripeDependencyError:
                warn(
                    "Install 'fairx[stripe]' to enable the Stripe "
                    'HTTP transport.',
                    category=RuntimeWarning,
                    stacklevel=2,
                )
        else:
            warn(
                'Stripe API key not provided but package is installed',
                category=ImportWarning,
                stacklevel=2,
            )

        self.stripe = stripe.StripeOperations(self, transport)
        self.stripe_optim_preview_prices = self.stripe.optim_preview_prices
        if transport is not None:
            self.stripe_create_checkout_session = (
                self.stripe.create_checkout_session
            )
            self.stripe_update_multicurrency_prices = (
                self.stripe.update_multicurrency_prices
            )
            self.stripe_optim_create_product = self.stripe.optim_create_product
            self.stripe_optim_create_checkout_session = (
                self.stripe.optim_create_checkout_session
            )
            self.stripe_optim_publish_prices = self.stripe.optim_publish_prices
            self.stripe_optim_apply_prices = self.stripe.optim_apply_prices
