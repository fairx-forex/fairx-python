"""Integration with Stripe"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from statistics import median
from typing import TYPE_CHECKING, Protocol, cast

from fairx import exceptions
from fairx._optim_validation import (
    normalise_country_code,
    uuid_segment,
    validate_count,
    validate_percent_assigned_variant,
    validate_price,
)
from fairx.country_data import COUNTRY_DATA, country_to_currency_code
from fairx.models import (
    CheckoutCart,
    CheckoutItem,
    CountryAmount,
    CurrencyResolutionStrategy,
    HistoricalPricePoint,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
    PublishedCountryPrice,
    SameCurrencyPolicy,
    StripeCurrencyOptionCandidate,
)

dependency_issue: str | None = None
_import_error: ImportError | None = None

try:
    import stripe

    from stripe.params.checkout import SessionCreateParams

    CheckoutCreateParams = SessionCreateParams
except ImportError as error:
    _import_error = error
    if error.name == 'stripe' and isinstance(error, ModuleNotFoundError):
        dependency_issue = 'Stripe is not installed'
    else:
        dependency_issue = (
            'The installed Stripe SDK is incompatible or incomplete'
        )


if TYPE_CHECKING:
    import sys

    from collections.abc import Sequence

    from stripe.params.checkout import SessionCreateParamsLineItem

    from fairx.models import ProductMapping

    if sys.version_info >= (3, 11):
        from typing import Unpack
    else:
        from typing_extensions import Unpack
    from fairx.client import Client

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


def require_stripe() -> None:
    """Raise the installation error captured at startup, if any."""
    if _import_error is not None:
        raise exceptions.StripeDependencyError from _import_error


def create_http_transport() -> stripe.HTTPXClient:
    """Initialise Stripe's transport without making an API request."""
    require_stripe()
    try:
        return stripe.HTTPXClient(allow_sync_methods=True)
    except ImportError as error:
        raise exceptions.StripeDependencyError from error


def get_stripe_client(api_key: str | None) -> stripe.StripeClient:
    """Get a Stripe client instance with the given API key."""
    require_stripe()
    if not api_key:
        raise exceptions.StripeMissingApiKeyError
    return stripe.StripeClient(api_key, http_client=create_http_transport())


def configured_stripe_client(client: Client) -> stripe.StripeClient:
    """Use this FairX client's validated transport and current Stripe key."""
    require_stripe()
    if not (key := client.settings.stripe_api_key):
        raise exceptions.StripeMissingApiKeyError
    transport = client.stripe._transport  # noqa: SLF001
    if transport is None:
        raise exceptions.StripeDependencyError
    return stripe.StripeClient(key, http_client=transport)


def resolve_amounts(
    amounts: list[CountryAmount],
    strategy: CurrencyResolutionStrategy = 'population_weighted_mean',
) -> float:
    """Collapse per-country amounts into a single value using the strategy."""
    if not amounts:
        msg = 'No amounts provided'
        raise ValueError(msg)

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
        weighted_sum = 0.0
        total_pop = 0
        for a in amounts:
            pop = COUNTRY_DATA.get(
                a.country.upper(),
                {'population': 0},
            )['population']
            weighted_sum += a.amount * pop
            total_pop += pop

        if total_pop == 0:
            return median(values)

        return weighted_sum / total_pop
    msg = f'Unknown strategy: {strategy}'
    raise ValueError(msg)


def stripe_currency_for_country(country: str) -> str:
    """Return the FairX denomination if Stripe still accepts it."""
    currency = country_to_currency_code(country)
    if currency in {'bgn', 'hrk'}:
        msg = f'Stripe no longer accepts {currency.upper()} payments'
        raise exceptions.StripeInvalidPriceError(msg)
    return currency


def stripe_charge_increment(currency: str) -> int:
    """Stripe encodes whole ISK and UGX charges in hundredths of a unit."""
    return 100 if currency.lower() in {'isk', 'ugx'} else 1


def format_amount_for_stripe(amount: float, currency: str) -> int:
    """Convert a raw conversion amount to Stripe's smallest currency unit."""
    exponent = CURRENCY_EXPONENTS.get(currency.lower(), 2)
    scaled = Decimal(str(amount)) * (Decimal(10) ** exponent)
    increment = stripe_charge_increment(currency)
    steps = (scaled / increment).to_integral_value(rounding=ROUND_HALF_UP)
    return int(steps) * increment


def parse_amount_from_stripe(
    unit_amount: int | str | Decimal,
    currency: str,
) -> float:
    """Convert a Stripe smallest-unit amount back to a decimal amount."""
    exponent = CURRENCY_EXPONENTS.get(currency.lower(), 2)
    return float(Decimal(str(unit_amount)) / (Decimal(10) ** exponent))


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
    stripe_client = configured_stripe_client(client)

    source_currency = stripe_currency_for_country(source_country)

    amounts = {
        source_currency: format_amount_for_stripe(new_amount, source_currency)
    }

    # Group target countries by their resolved currency
    currency_to_countries: dict[str, list[str]] = {}
    for country in target_countries:
        currency = stripe_currency_for_country(country)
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
            result = client.convert.amount(source_country, country, new_amount)
            country_amounts.append(
                CountryAmount(country=country, amount=result.raw_value)
            )

        resolved = resolve_amounts(
            country_amounts, currency_resolution_strategy
        )
        amounts[currency] = format_amount_for_stripe(resolved, currency)

    apply_price_amounts(stripe_client, price_id, amounts)


def apply_price_amounts(
    stripe_client: stripe.StripeClient, price_id: str, amounts: dict[str, int]
) -> None:
    """Check the default price before updating additional currencies."""
    prices = stripe_client.v1.prices
    current = prices.retrieve(price_id)
    if not current.active:
        msg = f'Stripe Price {price_id} is archived'
        raise exceptions.StripeInvalidPriceError(msg)
    if current.currency in amounts:
        default_amount = current.unit_amount_decimal
        if default_amount is None:
            default_amount = current.unit_amount
        if default_amount != amounts[current.currency]:
            msg = (
                f'Create a replacement Stripe Price to change the default '
                f'{current.currency.upper()} amount on {price_id} to '
                f'{amounts[current.currency]} minor units.'
            )
            raise exceptions.StripePriceReplacementRequiredError(msg)

    options: dict[str, stripe.params.PriceUpdateParamsCurrencyOptions] = {
        currency: {'unit_amount': amount}
        for currency, amount in amounts.items()
        if currency != current.currency
    }
    if options:
        prices.update(price_id, {'currency_options': options})


def submit_checkout_session(
    stripe_client: stripe.StripeClient, params: CheckoutCreateParams
) -> stripe.checkout.Session:
    """Route Stripe request options separately from Checkout form fields."""
    require_stripe()
    if params.get('idempotency_key') == '':
        msg = 'A checkout idempotency key must be non-empty'
        raise ValueError(msg)

    fields = dict(params)
    options = {
        name: fields.pop(name)
        for name in stripe.RequestOptions.__annotations__
        if name in fields
    }
    payload = cast('CheckoutCreateParams', fields)
    if options:
        return stripe_client.v1.checkout.sessions.create(
            payload, options=cast('stripe.RequestOptions', options)
        )
    return stripe_client.v1.checkout.sessions.create(payload)


def _checkout_currencies(
    source_country: str, transaction_country: str
) -> tuple[str, str]:
    """Resolve currencies for a cross-border checkout."""
    if source_country.strip().upper() == transaction_country.strip().upper():
        raise exceptions.StripeSameCountryError
    return (
        stripe_currency_for_country(source_country),
        stripe_currency_for_country(transaction_country),
    )


def create_checkout_session(
    client: Client,
    source_country: str,
    transaction_country: str,
    *,
    add_metadata: bool = False,
    **kwargs: Unpack[CheckoutCreateParams],
) -> stripe.checkout.Session:
    """
    Create a Stripe checkout session with FairX price injection.

    Converts the source amount to the target currency using FairX API and
    creates a Stripe checkout session with the converted amount. The amount is
    automatically converted to Stripe's smallest currency unit (cents).
    """
    stripe_client = configured_stripe_client(client)

    if not (line_items := kwargs.get('line_items')):
        raise exceptions.StripeLineItemsMissingError

    source_currency, transaction_currency = _checkout_currencies(
        source_country, transaction_country
    )

    updated_line_items: list[SessionCreateParamsLineItem] = []

    for line_item in line_items:
        if 'price' in line_item:
            raise exceptions.StripePriceTypeIncludedError
        if not (price_data := line_item.get('price_data')):
            raise exceptions.StripePriceDataMissingError
        if 'currency' in price_data:
            raise exceptions.StripeCurrencyIncludedError
        if 'unit_amount_decimal' in price_data:
            raise exceptions.StripeUnitAmountDecimalIncludedError
        if not (unit_amount := price_data.get('unit_amount')):
            raise exceptions.StripeUnitAmountMissingError

        source_amount = parse_amount_from_stripe(unit_amount, source_currency)

        transaction_amount = client.convert.amount(
            source_country,
            transaction_country,
            source_amount,
        ).raw_value

        price_data = price_data.copy()
        price_data['currency'] = transaction_currency
        price_data['unit_amount'] = format_amount_for_stripe(
            transaction_amount,
            price_data['currency'],
        )

        updated_line_items.append({**line_item, 'price_data': price_data})

    if add_metadata:
        metadata = kwargs.get('metadata', {})
        if isinstance(metadata, stripe.StripeObject):
            metadata = metadata.to_dict()
        kwargs['metadata'] = {
            **metadata,
            'fairx_source_country': source_country,
            'fairx_transaction_country': transaction_country,
        }
    kwargs['line_items'] = updated_line_items

    return submit_checkout_session(stripe_client, kwargs)


class PricingProvider(Protocol):
    """Interface for one selected payment provider adapter."""

    def preview(
        self,
        recommendations: list[PriceRecommendation],
    ) -> Sequence[StripeCurrencyOptionCandidate]:
        """Convert recommendations to provider-specific previews."""

    def apply(
        self,
        approved_candidates: list[StripeCurrencyOptionCandidate],
        provider_price_id: str,
    ) -> None:
        """Apply approved candidates to an existing provider price."""

    def checkout(
        self,
        priced_items: list[tuple[CheckoutItem, PriceRecommendation]],
        options: CheckoutCreateParams,
    ) -> object:
        """Create a provider checkout priced by the recommendations."""


def _stripe_currency_for_country(country_code: str) -> str:
    """Resolve the FairX denomination and reject retired Stripe currencies."""
    try:
        return stripe_currency_for_country(country_code)
    except exceptions.StripeInvalidPriceError as error:
        raise exceptions.OptimInvalidPriceError(str(error)) from error


class StripeOptimAdapter:
    """Stripe implementation of the FairX pricing provider interface."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        sdk: stripe.StripeClient | None = None,
    ) -> None:
        """Use an existing Stripe client or initialise one from a key."""
        self._stripe_client = (
            sdk if sdk is not None else get_stripe_client(api_key)
        )

    def preview(
        self, recommendations: list[PriceRecommendation]
    ) -> list[StripeCurrencyOptionCandidate]:
        """Convert FairX recommendations to Stripe currency amounts."""
        return _resolve_recommendations_for_stripe(recommendations)

    def apply(
        self,
        currency_options: list[StripeCurrencyOptionCandidate],
        provider_price_id: str,
    ) -> None:
        """Update a Stripe price's currency options from recommendations."""
        amounts = {
            item.currency: item.stripe_unit_amount for item in currency_options
        }
        try:
            apply_price_amounts(
                self._stripe_client, provider_price_id, amounts
            )
        except exceptions.StripePriceReplacementRequiredError as error:
            raise exceptions.OptimPriceReplacementRequiredError(
                str(error)
            ) from error
        except exceptions.StripeInvalidPriceError as error:
            raise exceptions.OptimInvalidPriceError(str(error)) from error

    def checkout(
        self,
        priced_items: list[tuple[CheckoutItem, PriceRecommendation]],
        options: CheckoutCreateParams,
    ) -> stripe.checkout.Session:
        """Create a Stripe checkout session priced by FairX."""
        line_items: list[SessionCreateParamsLineItem] = []
        for item, recommendation in priced_items:
            currency = _stripe_currency_for_country(
                recommendation.country_code
            )
            unit_amount = format_amount_for_stripe(
                recommendation.price_recommendation, currency
            )
            line_items.append(
                {
                    'price_data': {
                        'product': item.stripe_product_id,
                        'currency': currency,
                        'unit_amount': unit_amount,
                    },
                    'quantity': item.quantity,
                }
            )

        return submit_checkout_session(
            self._stripe_client, {**options, 'line_items': line_items}
        )


def _resolve_recommendations_for_stripe(
    recommendations: list[PriceRecommendation],
) -> list[StripeCurrencyOptionCandidate]:
    """Resolve country recommendations into Stripe currency options."""
    require_stripe()
    product_ids = {
        recommendation.product_id for recommendation in recommendations
    }
    if len(product_ids) > 1:
        msg = 'Recommendations must belong to one FairX product'
        raise ValueError(msg)

    if not recommendations:
        return []

    product_id = recommendations[0].product_id
    by_currency: dict[str, list[CountryAmount]] = {}
    for rec in recommendations:
        currency = _stripe_currency_for_country(rec.country_code)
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
            StripeCurrencyOptionCandidate(
                product_id=product_id,
                currency=currency,
                recommended_price=resolved_amount,
                stripe_unit_amount=format_amount_for_stripe(
                    resolved_amount, currency
                ),
                countries=[amount.country for amount in amounts],
            )
        )
    return result


def optim_preview_prices(
    recommendations: list[PriceRecommendation],
) -> list[StripeCurrencyOptionCandidate]:
    """Resolve caller-held recommendations into reviewable candidates."""
    return _resolve_recommendations_for_stripe(recommendations)


def _validated_candidates(
    candidates: list[StripeCurrencyOptionCandidate],
) -> list[StripeCurrencyOptionCandidate]:
    """Check the entire reviewed batch before making any external write."""
    currencies = [candidate.currency.lower() for candidate in candidates]
    if not candidates or len(currencies) != len(set(currencies)):
        msg = 'Pass at least one candidate with unique currencies'
        raise ValueError(msg)
    product_ids = {uuid_segment(item.product_id) for item in candidates}
    if len(product_ids) != 1:
        msg = 'All candidates must belong to one FairX product'
        raise ValueError(msg)

    product_id = product_ids.pop()
    validated = []
    for candidate, currency in zip(candidates, currencies, strict=True):
        validate_price(candidate.recommended_price)
        amount = candidate.stripe_unit_amount
        validate_count('stripe_unit_amount', amount)
        increment = stripe_charge_increment(currency)
        if amount % increment:
            msg = (
                f'Stripe requires {currency.upper()} unit amounts '
                f'to be multiples of {increment}; preview the price again'
            )
            raise exceptions.OptimInvalidPriceError(msg)
        countries = [
            normalise_country_code(code) for code in candidate.countries
        ]
        if not countries or len(countries) != len(set(countries)):
            msg = 'Each candidate must include distinct, non-empty countries'
            raise ValueError(msg)
        for country in countries:
            if _stripe_currency_for_country(country) != currency:
                msg = (
                    f'{country} does not use the candidate currency {currency}'
                )
                raise ValueError(msg)
        validated.append(
            candidate.model_copy(
                update={
                    'product_id': product_id,
                    'currency': currency,
                    'countries': countries,
                }
            )
        )
    return validated


def optim_apply_prices(
    client: Client,
    stripe_price_id: str,
    approved_candidates: list[StripeCurrencyOptionCandidate],
    *,
    percent_assigned_variant: float = 100.0,
) -> list[HistoricalPricePoint]:
    """Apply approved Stripe prices, then record them in FairX history."""
    publication = optim_publish_prices(
        client,
        stripe_price_id,
        approved_candidates,
        percent_assigned_variant=percent_assigned_variant,
    )
    try:
        return client.optim.record_published_prices(publication)
    except Exception as error:
        raise exceptions.OptimPublicationHistoryError(publication) from error


def optim_publish_prices(
    client: Client,
    stripe_price_id: str,
    approved_candidates: list[StripeCurrencyOptionCandidate],
    *,
    percent_assigned_variant: float = 100.0,
) -> OptimPricePublication:
    """Publish once and capture the effective time for every country."""
    require_stripe()
    validate_percent_assigned_variant(percent_assigned_variant)
    candidates = _validated_candidates(approved_candidates)
    prices = []
    for candidate in candidates:
        price = parse_amount_from_stripe(
            candidate.stripe_unit_amount, candidate.currency
        )
        prices.extend(
            PublishedCountryPrice(country_code=code, price=price)
            for code in candidate.countries
        )
    StripeOptimAdapter(sdk=configured_stripe_client(client)).apply(
        candidates, provider_price_id=stripe_price_id
    )
    return OptimPricePublication(
        product_id=candidates[0].product_id,
        published_at=datetime.now(timezone.utc),
        percent_assigned_variant=percent_assigned_variant,
        prices=tuple(prices),
    )


def build_checkout_cart(
    country_code: str,
    stripe_product_ids: Sequence[str],
    mapping: ProductMapping,
) -> CheckoutCart:
    """Build a validated cart; repeated Stripe product IDs add quantity."""
    if isinstance(stripe_product_ids, str):
        msg = 'stripe_product_ids must be a list of IDs, not a string'
        raise exceptions.OptimInvalidCheckoutError(msg)
    quantities = Counter(stripe_product_ids)
    if unmapped := [
        stripe_id
        for stripe_id in quantities
        if stripe_id not in mapping.stripe_to_fairx
    ]:
        msg = f'No FairX product mapped for Stripe products: {unmapped}'
        raise exceptions.OptimInvalidCheckoutError(msg)
    return CheckoutCart(
        country_code=country_code,
        items=tuple(
            CheckoutItem(
                stripe_product_id=stripe_id,
                fairx_product_id=mapping.stripe_to_fairx[stripe_id],
                quantity=quantity,
            )
            for stripe_id, quantity in quantities.items()
        ),
    )


def optim_create_checkout_session(
    client: Client,
    cart: CheckoutCart,
    **kwargs: Unpack[CheckoutCreateParams],
) -> stripe.checkout.Session:
    """Create a one-time Stripe checkout session priced by FairX."""
    if 'line_items' in kwargs:
        msg = 'Do not pass line_items; FairX builds them from the cart'
        raise exceptions.OptimInvalidCheckoutError(msg)
    if kwargs.get('mode') != 'payment':
        msg = "Optim checkout supports mode='payment' only"
        raise exceptions.OptimInvalidCheckoutError(msg)

    require_stripe()
    country = cart.country_code
    _stripe_currency_for_country(country)
    adapter = StripeOptimAdapter(sdk=configured_stripe_client(client))

    recommendations: dict[str, PriceRecommendation] = {}
    for item in cart.items:
        product_id = item.fairx_product_id
        if product_id in recommendations:
            continue
        try:
            recommendations[product_id] = client.optim.get_recommendation(
                product_id, country
            )
        except exceptions.OptimRecommendationNotFoundError as error:
            msg = (
                f'No FairX recommendation for product {product_id}'
                f' in country {country}'
            )
            raise exceptions.OptimRecommendationNotFoundError(msg) from error

    return adapter.checkout(
        [
            (item, recommendations[item.fairx_product_id])
            for item in cart.items
        ],
        kwargs,
    )


def optim_create_product(
    client: Client,
    stripe_product_id: str,
    product_category: str,
    *,
    product_name: str,
) -> OptimProduct:
    """Verify the Stripe product and register merchant-supplied details."""
    stripe_client = configured_stripe_client(client)
    stripe_client.v1.products.retrieve(stripe_product_id)
    return client.optim.create_product(product_name, product_category)


class StripeOperations:
    """Preview prices locally and use Stripe services when configured."""

    optim_preview_prices = staticmethod(optim_preview_prices)

    def __init__(
        self, client: Client, transport: stripe.HTTPXClient | None
    ) -> None:
        """Bind remote operations when Stripe can send requests."""
        self._transport = transport
        if transport is None:
            return
        self.create_checkout_session = partial(create_checkout_session, client)
        self.update_multicurrency_prices = partial(
            update_multicurrency_prices, client
        )
        self.optim_publish_prices = partial(optim_publish_prices, client)
        self.optim_apply_prices = partial(optim_apply_prices, client)
        self.optim_create_checkout_session = partial(
            optim_create_checkout_session, client
        )
        self.optim_create_product = partial(optim_create_product, client)
