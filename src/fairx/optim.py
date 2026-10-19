"""FairX Price Optimization integration"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Protocol

from fairx import exceptions
from fairx.models import (
    CountryAmount,
    CurrencyResolutionStrategy,
    OptimProduct,
    PriceRecommendation,
    StripeCurrencyOptionPreview,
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
    ) -> list[StripeCurrencyOptionPreview]:
        """Convert FairX recommendations to Stripe currency amounts."""
        return _resolve_recommendations_for_stripe(recommendations)

    def apply(
        self,
        currency_options: list[StripeCurrencyOptionPreview],
        provider_price_id: str,
    ) -> None:
        """Update a Stripe price's currency options from recommendations."""
        stripe_currency_options = {
            option.currency: {'unit_amount': option.stripe_unit_amount}
            for option in currency_options
        }
        self._stripe_client.prices.update(
            provider_price_id,
            {'currency_options': stripe_currency_options},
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


def _resolve_recommendations_for_stripe(
    recommendations: list[PriceRecommendation],
) -> list[StripeCurrencyOptionPreview]:
    """Resolve country recommendations into Stripe currency options."""
    by_currency: dict[str, list[CountryAmount]] = {}
    for rec in recommendations:
        currency = country_to_currency_code(rec.country_code)
        by_currency.setdefault(currency, []).append(
            CountryAmount(
                country=rec.country_code,
                amount=rec.price_recommendation,
            )
        )

    result = []
    for currency, amounts in by_currency.items():
        resolved_amount = resolve_amounts(amounts, 'population_weighted_mean')
        result.append(
            StripeCurrencyOptionPreview(
                currency=currency,
                recommended_price=resolved_amount,
                stripe_unit_amount=format_amount_for_stripe(
                    resolved_amount, currency
                ),
                countries=[amount.country for amount in amounts],
            )
        )
    return result


def _get_recommendations_for_stripe(
    client: Client,
    product_id: str,
    *,
    page: int,
    per_page: int,
    country_code: str | None,
) -> list[PriceRecommendation]:
    """Fetch a complete product scope or one explicitly selected country."""
    recommendations = client.optim_get_recommendations(
        product_id,
        page=page,
        per_page=per_page,
        country_code=country_code,
    )
    if country_code is not None:
        return recommendations

    while len(recommendations) % per_page == 0:
        next_page = page + len(recommendations) // per_page
        next_recommendations = client.optim_get_recommendations(
            product_id,
            page=next_page,
            per_page=per_page,
        )
        recommendations.extend(next_recommendations)
        if len(next_recommendations) < per_page:
            break

    return recommendations


def preview_fairx_price_reco_for_stripe(
    client: Client,
    product_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
) -> list[StripeCurrencyOptionPreview]:
    """Format FairX Optim recommendations for Stripe without calling Stripe."""
    recommendations = _get_recommendations_for_stripe(
        client,
        product_id,
        page=page,
        per_page=per_page,
        country_code=country_code,
    )
    return _resolve_recommendations_for_stripe(recommendations)


def apply_stripe_prices(  # noqa: PLR0913
    client: Client,
    product_id: str,
    stripe_price_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
    record_price_update_in_fairx_optim: bool = False,
    percent_assigned_variant: float = 100.0,
) -> None:
    """Apply recommendations and optionally record published price variants."""
    recommendations = _get_recommendations_for_stripe(
        client,
        product_id,
        page=page,
        per_page=per_page,
        country_code=country_code,
    )
    currency_options = _resolve_recommendations_for_stripe(recommendations)
    StripeOptimAdapter(client.settings.stripe_api_key).apply(
        currency_options, stripe_price_id
    )
    if record_price_update_in_fairx_optim:
        start_date = datetime.now(timezone.utc)
        for recommendation in recommendations:
            client.optim_create_historical_price(
                product_id,
                recommendation.price_recommendation,
                recommendation.country_code,
                start_date,
                percent_assigned_variant,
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


