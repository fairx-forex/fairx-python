"""Stripe operations exposed by a configured FairX client."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING
from warnings import warn

from fairx import exceptions, optim, stripe

if TYPE_CHECKING:
    from stripe import HTTPXClient

    from fairx.client import Client


class StripeOperations:
    """Preview prices locally and use Stripe services when configured."""

    optim_preview_prices = staticmethod(optim.preview_stripe_prices)

    def __init__(self, client: Client) -> None:
        """Bind remote operations when Stripe credentials are configured."""
        self._transport: HTTPXClient | None = None
        if not client.settings.stripe_api_key:
            return
        try:
            self._transport = stripe.create_http_transport()
        except exceptions.StripeDependencyError:
            warn(
                "Install 'fairx[stripe]' to enable the Stripe HTTP transport.",
                category=RuntimeWarning,
                stacklevel=3,
            )
            return
        self.create_checkout_session = partial(
            stripe.create_checkout_session, client
        )
        self.update_multicurrency_prices = partial(
            stripe.update_multicurrency_prices, client
        )
        self.optim_publish_prices = partial(
            optim.publish_stripe_prices, client
        )
        self.optim_apply_prices = partial(optim.apply_stripe_prices, client)
        self.optim_create_checkout_session = partial(
            optim.stripe_create_checkout_session, client
        )
        self.optim_create_product = partial(
            optim.create_product_from_stripe, client
        )
