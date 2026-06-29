"""Integration with Stripe"""

from __future__ import annotations

import json

from decimal import ROUND_HALF_UP, Decimal
from importlib import resources
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

import stripe

from fairx.models import (
    CountryAmount,
    CurrencyResolutionStrategy,
    SameCurrencyPolicy,
)

if TYPE_CHECKING:
    from fairx.client import Client

_DATA_DIR = Path(__file__).parent

# Maps currency codes to their minor-unit exponent (number of decimal places).
# Most currencies are 2-decimal (e.g. USD → cents), including all unlisted
# currencies.
# https://docs.stripe.com/currencies#zero-decimal
# https://docs.stripe.com/currencies#three-decimal
CURRENCY_EXPONENTS: dict[str, int] = {
    # Zero-decimal currencies (exponent 0)
    'bif': 0,
    'clp': 0,
    'djf': 0,
    'gnf': 0,
    'jpy': 0,
    'kmf': 0,
    'krw': 0,
    'mga': 0,
    'pyg': 0,
    'rwf': 0,
    'vnd': 0,
    'vuv': 0,
    'xaf': 0,
    'xof': 0,
    'xpf': 0,
    # Three-decimal currencies (exponent 3)
    'bhd': 3,
    'jod': 3,
    'kwd': 3,
    'omr': 3,
    'tnd': 3,
}

_country_data_map: dict[str, dict[str, str]] | None = None
_country_population_map: dict[str, int] | None = None


def _load_country_data_map() -> dict[str, dict[str, str]]:
    global _country_data_map  # noqa: PLW0603
    if _country_data_map is None:
        # Load from package data reliably
        data = (
            resources.files('fairx')
            .joinpath('country_data_map.json')
            .read_text()
        )
        _country_data_map = json.loads(data)
    return _country_data_map


def _load_country_population_map() -> dict[str, int]:
    global _country_population_map  # noqa: PLW0603
    if _country_population_map is None:
        data = (
            resources.files('fairx')
            .joinpath('country_population_map.json')
            .read_text()
        )
        _country_population_map = json.loads(data)
    return _country_population_map


def country_to_currency_code(country_code: str) -> str:
    """Map an ISO 3166-1 alpha-3 country code to its ISO 4217 currency code"""
    data_map = _load_country_data_map()
    entry = data_map.get(country_code.upper())
    if entry is None:
        msg = f'Unknown country code: {country_code}'
        raise ValueError(msg)
    return entry['currency'].lower()


def resolve_amounts(
    amounts: list[CountryAmount],
    strategy: CurrencyResolutionStrategy = 'population_weighted_mean',
) -> float:
    """Collapse per-country amounts into a single value using the strategy."""
    if len(amounts) == 1:
        return amounts[0].amount

    values = [a.amount for a in amounts]

    if strategy == 'highest':
        return max(values)
    if strategy == 'lowest':
        return min(values)
    if strategy == 'median':
        return median(values)
    # population_weighted_mean
    if strategy == 'population_weighted_mean':
        pop_map = _load_country_population_map()
        weighted_sum = 0.0
        total_pop = 0
        for a in amounts:
            pop = pop_map.get(a.country.upper(), 0)
            weighted_sum += a.amount * pop
            total_pop += pop

        if total_pop == 0:
            return median(values)

        return weighted_sum / total_pop
    msg = f'Unknown strategy: {strategy}'
    raise ValueError(msg)


def format_amount_for_stripe(amount: float, currency: str) -> int:
    """Convert a raw conversion amount to Stripe's smallest currency unit."""
    exponent = CURRENCY_EXPONENTS.get(currency.lower(), 2)
    scaled = Decimal(str(amount)) * (Decimal(10) ** exponent)
    return int(scaled.to_integral_value(rounding=ROUND_HALF_UP))


def update_multicurrency_prices(  # noqa: PLR0913
    client: Client,
    price_id: str,
    new_amount: float,
    source_country: str,
    target_countries: set[str],
    currency_resolution_strategy: CurrencyResolutionStrategy = 'population_weighted_mean',  # noqa: E501
    same_currency_policy: SameCurrencyPolicy = 'preserve_source',
) -> None:
    """
    Update Stripe prices for a given product with multi-currency options.

    Converts the source amount to target currencies using FairX API and updates
    the Stripe price with currency-specific pricing options. All amounts are
    automatically converted to Stripe's smallest currency units (cents).
    """
    stripe.api_key = client.settings.stripe_api_key
    if not stripe.api_key:
        raise ValueError(  # noqa: TRY003
            'Stripe API key is not configured.'  # noqa: EM101
        )
    stripe.default_http_client = stripe.HTTPXClient(allow_sync_methods=True)

    source_currency = country_to_currency_code(source_country)

    currency_options: dict[str, dict[str, int]] = {
        source_currency: {
            'unit_amount': format_amount_for_stripe(
                new_amount, source_currency
            ),
        }
    }

    # Group target countries by their resolved currency
    currency_to_countries: dict[str, list[str]] = {}
    for country in target_countries:
        currency = country_to_currency_code(country)
        currency_to_countries.setdefault(currency, []).append(country)

    # Convert and resolve each currency group
    for currency, countries in currency_to_countries.items():
        # Same-currency collision:
        # One or more target countries share the source currency.
        if (
            currency == source_currency
            and same_currency_policy == 'preserve_source'
        ):
            continue  # Preserve source: don't reprice
        # Other same currency policies: do reprice

        country_amounts: list[CountryAmount] = []

        # For reprice_source_include_source, seed the pool with the
        # source country's original amount so it participates in
        # resolution alongside target countries.
        if (
            currency == source_currency
            and same_currency_policy == 'reprice_source_include_source'
        ):
            country_amounts.append(
                CountryAmount(country=source_country, amount=new_amount)
            )

        for country in countries:
            result = client.convert(source_country, country, new_amount)
            country_amounts.append(
                CountryAmount(country=country, amount=result.raw_value)
            )

        resolved = resolve_amounts(
            country_amounts, currency_resolution_strategy
        )
        currency_options[currency] = {
            'unit_amount': format_amount_for_stripe(resolved, currency),
        }

    stripe.Price.modify(price_id, currency_options=currency_options)
