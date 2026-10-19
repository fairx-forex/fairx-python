"""FairX Price Optimization integration"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Protocol

from fairx import exceptions
from fairx.country_data import countries_for_currency
from fairx.models import (
    CountryAmount,
    HistoricalPricePoint,
    OptimProduct,
    PriceRecommendation,
    StripePricePreview,
)
from fairx.stripe import (
    country_to_currency_code,
    format_amount_for_stripe,
    get_stripe_client,
    parse_amount_from_stripe,
    resolve_amounts,
)

if TYPE_CHECKING:
    import sys

    from collections.abc import Sequence

    import stripe

    from fairx.client import Client
    from fairx.stripe import CheckoutCreateParams

    if sys.version_info >= (3, 11):
        from typing import Unpack
    else:
        from typing_extensions import Unpack


class PricingProvider(Protocol):
    """Interface for one selected payment provider adapter."""

    def preview(
        self,
        recommendations: list[PriceRecommendation],
    ) -> Sequence[object]:
        """Convert recommendations to provider-specific previews."""

    def apply(
        self,
        recommendations: list[PriceRecommendation],
        provider_price_id: str,
    ) -> None:
        """Apply recommendations to an existing provider price."""

    def checkout(
        self,
        recommendation: PriceRecommendation,
        region_code: str,
        *,
        add_metadata: bool,
        options: dict[str, Any],
    ) -> object:
        """Create a provider checkout using the recommendation."""


class StripeOptimAdapter:
    """Stripe implementation of the FairX pricing provider interface."""

    def __init__(self, api_key: str | None) -> None:
        """Create an adapter backed by the configured Stripe client."""
        self._stripe_client = get_stripe_client(api_key)

    def preview(
        self, recommendations: list[PriceRecommendation]
    ) -> list[StripePricePreview]:
        """Convert FairX recommendations to Stripe currency amounts."""
        return _format_fairx_optim_recommendations_for_stripe(recommendations)

    def apply(
        self,
        recommendations: list[PriceRecommendation],
        provider_price_id: str,
    ) -> None:
        """Update a Stripe price's currency options from recommendations."""
        # Group countries by currency; resolve to one amount per currency.
        by_currency: dict[str, list[CountryAmount]] = {}
        for rec in recommendations:
            currency = country_to_currency_code(rec.country_code)
            by_currency.setdefault(currency, []).append(
                CountryAmount(
                    country=rec.country_code,
                    amount=rec.price_recommendation,
                )
            )
        currency_options: dict[str, dict[str, int]] = {}
        for currency, amounts in by_currency.items():
            resolved = resolve_amounts(amounts, 'population_weighted_mean')
            currency_options[currency] = {
                'unit_amount': format_amount_for_stripe(resolved, currency),
            }
        self._stripe_client.prices.update(
            provider_price_id,
            {'currency_options': currency_options},
        )

    def checkout(
        self,
        recommendation: PriceRecommendation,
        region_code: str,
        *,
        add_metadata: bool,
        options: dict[str, Any],
    ) -> stripe.checkout.Session:
        """Create a Stripe checkout session with a FairX-derived price."""
        stripe_client = self._stripe_client

        if not (line_items := options.get('line_items')):
            raise exceptions.StripeLineItemsMissingError

        for line_item in line_items:
            if 'price' in line_item:
                raise exceptions.StripePriceTypeIncludedError
            if not (price_data := line_item.get('price_data')):
                raise exceptions.StripePriceDataMissingError
            if 'currency' in price_data:
                raise exceptions.StripeCurrencyIncludedError
            if 'unit_amount_decimal' in price_data:
                raise exceptions.StripeUnitAmountDecimalIncludedError
            # FairX supplies unit_amount from the recommendation.
            if 'unit_amount' in price_data:
                raise exceptions.StripeUnitAmountIncludedError

        currency = country_to_currency_code(region_code)
        unit_amount = format_amount_for_stripe(
            recommendation.price_recommendation, currency
        )
        checkout_options = dict(options)
        checkout_options['line_items'] = [
            {
                **line_item,
                'price_data': {
                    **line_item['price_data'],
                    'currency': currency,
                    'unit_amount': unit_amount,
                },
            }
            for line_item in line_items
        ]

        if add_metadata:
            checkout_options['metadata'] = {
                **options.get('metadata', {}),
                'fairx_product_id': recommendation.product_id,
                'fairx_transaction_country': region_code,
            }

        return stripe_client.checkout.sessions.create(checkout_options)


def _format_fairx_optim_recommendations_for_stripe(
    recommendations: list[PriceRecommendation],
) -> list[StripePricePreview]:
    """Format FairX Optim recommendations as Stripe-ready price previews."""
    result = []
    for rec in recommendations:
        currency = country_to_currency_code(rec.country_code)
        result.append(
            StripePricePreview(
                country_code=rec.country_code,
                currency=currency,
                recommended_price=rec.price_recommendation,
                stripe_unit_amount=format_amount_for_stripe(
                    rec.price_recommendation, currency
                ),
            )
        )
    return result


def preview_fairx_price_reco_for_stripe(
    client: Client,
    product_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
) -> list[StripePricePreview]:
    """Format FairX Optim recommendations for Stripe without calling Stripe."""
    recommendations = client.optim_get_recommendations(
        product_id, page=page, per_page=per_page, country_code=country_code
    )
    return _format_fairx_optim_recommendations_for_stripe(recommendations)


def apply_stripe_prices(  # noqa: PLR0913
    client: Client,
    product_id: str,
    stripe_price_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
) -> None:
    """Apply a product's recommendations to a Stripe catalog price."""
    recommendations = client.optim_get_recommendations(
        product_id, page=page, per_page=per_page, country_code=country_code
    )
    StripeOptimAdapter(client.settings.stripe_api_key).apply(
        recommendations, stripe_price_id
    )


def stripe_create_checkout_session(
    client: Client,
    product_id: str,
    transaction_country: str,
    *,
    add_metadata: bool = False,
    **kwargs: Unpack[CheckoutCreateParams],
) -> stripe.checkout.Session:
    """Create a Stripe checkout session using a country recommendation."""
    # validate before the API round-trip — same ordering as API 1
    line_items = kwargs.get('line_items')
    if not line_items:
        raise exceptions.StripeLineItemsMissingError
    for item in line_items:
        if 'price' in item:
            raise exceptions.StripePriceTypeIncludedError
        if not (price_data := item.get('price_data')):
            raise exceptions.StripePriceDataMissingError
        if 'currency' in price_data:
            raise exceptions.StripeCurrencyIncludedError
        if 'unit_amount_decimal' in price_data:
            raise exceptions.StripeUnitAmountDecimalIncludedError
        if 'unit_amount' in price_data:
            raise exceptions.StripeUnitAmountIncludedError

    recommendation = client.optim_get_recommendation(
        product_id, transaction_country
    )
    return StripeOptimAdapter(client.settings.stripe_api_key).checkout(
        recommendation,
        transaction_country,
        add_metadata=add_metadata,
        options=dict(kwargs),
    )


def create_product_from_stripe(
    client: Client,
    stripe_product_id: str,
    product_category: str,
    *,
    product_name: str | None = None,
) -> OptimProduct:
    """Register a Stripe product in FairX Optim."""
    stripe_client = get_stripe_client(client.settings.stripe_api_key)
    stripe_product = stripe_client.products.retrieve(stripe_product_id)
    name = product_name if product_name is not None else stripe_product.name
    return client.optim_create_product(name, product_category)


def sync_stripe_prices(  # noqa: PLR0913
    client: Client,
    product_id: str,
    stripe_product_id: str,
    *,
    target_countries: list[str] | None = None,
    include_inactive: bool = True,
    percent_assigned_variant: float = 100.0,
) -> list[HistoricalPricePoint]:
    """Import fixed Stripe prices as FairX historical price points."""
    stripe_client = get_stripe_client(client.settings.stripe_api_key)

    list_params: dict[str, Any] = {
        'product': stripe_product_id,
        'limit': 100,
        'expand': ['data.currency_options'],
    }
    if not include_inactive:
        list_params['active'] = True

    target_set = (
        {c.upper() for c in target_countries}
        if target_countries is not None
        else None
    )
    created: list[HistoricalPricePoint] = []

    for price in stripe_client.prices.list(list_params).auto_paging_iter():
        base_unit_amount = price.unit_amount
        if base_unit_amount is None:
            base_unit_amount = getattr(price, 'unit_amount_decimal', None)
        if base_unit_amount is None:
            continue  # skip metered/tiered prices with no fixed unit amount

        start_date = datetime.fromtimestamp(
            price.created, tz=timezone.utc
        ).isoformat()

        # base currency + any currency_options already set on this price
        currencies: dict[str, int | str] = {
            price.currency: base_unit_amount,
        }
        currency_options = getattr(price, 'currency_options', None)
        if currency_options:
            for cur, opts in currency_options.items():
                unit = getattr(opts, 'unit_amount', None)
                if unit is None:
                    unit = getattr(opts, 'unit_amount_decimal', None)
                if unit is not None:
                    currencies[cur] = unit

        for currency, unit_amount in currencies.items():
            country_list = countries_for_currency(currency)
            if target_set is not None:
                country_list = [c for c in country_list if c in target_set]

            amount = parse_amount_from_stripe(unit_amount, currency)
            for country_code in country_list:
                hp = client.optim_create_historical_price(
                    product_id,
                    amount,
                    country_code,
                    start_date,
                    percent_assigned_variant,
                )
                created.append(hp)

    return created
