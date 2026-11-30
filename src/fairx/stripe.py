"""Integration with Stripe"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import TYPE_CHECKING, cast

from fairx import exceptions
from fairx.country_data import COUNTRY_DATA, country_to_currency_code
from fairx.models import (
    CountryAmount,
    CurrencyResolutionStrategy,
    SameCurrencyPolicy,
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

    from stripe.params.checkout import SessionCreateParamsLineItem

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
            result = client.convert(source_country, country, new_amount)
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

        transaction_amount = client.convert(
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
