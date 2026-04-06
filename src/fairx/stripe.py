"""Integration with Stripe"""

from __future__ import annotations

from typing import TYPE_CHECKING

import stripe

if TYPE_CHECKING:
    from fairx.client import Client


def update_multicurrency_prices(
    client: Client,
    price_id: str,
    new_amount: int,
    source_currency: str,
    target_currencies: set[str],
) -> None:
    """Update Stripe prices for a given product"""
    stripe.api_key = client.settings.stripe_api_key
    stripe.default_http_client = stripe.HTTPXClient(allow_sync_methods=True)

    new_prices = {
        source_currency: {
            'unit_amount': new_amount,
        }
    }

    for currency in target_currencies:
        new_prices[currency] = {
            'unit_amount': int(
                client.convert(source_currency, currency, new_amount).raw_value
            )
            * 100,  # Convert to cents
        }

    stripe.Price.modify(price_id, currency_options=new_prices)
