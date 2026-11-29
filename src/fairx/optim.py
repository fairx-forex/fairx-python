"""FairX Price Optimization integration"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from math import isfinite
from typing import TYPE_CHECKING, Literal, Protocol
from uuid import UUID

from niquests import HTTPError

from fairx import exceptions
from fairx.country_data import country_to_currency_code
from fairx.exceptions import OptimProductNotFoundError
from fairx.models import (
    CheckoutCart,
    CheckoutItem,
    CountryAmount,
    HistoricalPricePoint,
    OptimPage,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
    PublishedCountryPrice,
    StripeCurrencyOptionCandidate,
)

OPTIM_MIN_PERCENT_ASSIGNED_VARIANT = 0.0
OPTIM_MAX_PERCENT_ASSIGNED_VARIANT = 100.0
OPTIM_MAX_PER_PAGE = 100
COUNTRY_CODE_LENGTH = 3
UUID_MAX_INT = (1 << 128) - 1
HTTP_STATUS_BAD_REQUEST = 400
HTTP_STATUS_SERVICE_UNAVAILABLE = 503
HTTP_STATUS_UNAUTHORIZED = 401
HTTP_STATUS_PAYMENT_REQUIRED = 402
HTTP_STATUS_NOT_FOUND = 404
HTTP_STATUS_TOO_MANY_REQUESTS = 429


def _check_response(
    response: Response,
    not_found: type[exceptions.OptimError] = OptimProductNotFoundError,
) -> None:
    """Translate known API failures and preserve the underlying HTTP error."""
    try:
        response.raise_for_status()
    except HTTPError as error:
        status = response.status_code
        if status == HTTP_STATUS_UNAUTHORIZED:
            if _error_message(response) == 'Missing API key':
                raise exceptions.MissingApiKeyError from error
            raise exceptions.InvalidApiKeyError from error
        if status == HTTP_STATUS_PAYMENT_REQUIRED:
            msg = 'API billing entitlement required'
            raise exceptions.OptimEntitlementRequiredError(msg) from error
        if status == HTTP_STATUS_TOO_MANY_REQUESTS:
            raise exceptions.RateLimitExceededError from error
        if status == HTTP_STATUS_NOT_FOUND:
            raise not_found from error
        if status == HTTP_STATUS_BAD_REQUEST:
            raise exceptions.OptimValidationError(
                _error_message(response) or 'Invalid Optim request'
            ) from error
        if status == HTTP_STATUS_SERVICE_UNAVAILABLE:
            raise exceptions.OptimServiceUnavailableError(
                _error_message(response) or 'Optim service unavailable'
            ) from error
        raise


def _error_message(response: Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ''
    if not isinstance(body, dict):
        return ''
    if isinstance(body.get('error'), str):
        return body['error']
    errors = body.get('errors')
    if not isinstance(errors, list):
        return ''
    return ', '.join(
        entry['message']
        for entry in errors
        if isinstance(entry, dict) and isinstance(entry.get('message'), str)
    )


def _product_path(product_id: str) -> str:
    return f'/v1/optim/products/{_uuid_segment(product_id)}'


def _uuid_segment(value: str) -> str:
    msg = f'Expected an Optim UUID, got {value!r}'
    try:
        parsed = UUID(value)
    except (AttributeError, TypeError, ValueError) as error:
        raise exceptions.OptimValidationError(msg) from error
    # FairX accepts RFC 9562 versions 1-8 and the Nil and Max UUIDs.
    if parsed.int not in (0, UUID_MAX_INT) and parsed.version not in range(
        1, 9
    ):
        raise exceptions.OptimValidationError(msg)
    return str(parsed)


def _historical_price_path(product_id: str, price_id: str) -> str:
    collection = f'{_product_path(product_id)}/historical-prices'
    return f'{collection}/{_uuid_segment(price_id)}'


def _country_code(value: str) -> str:
    if not (
        len(value) == COUNTRY_CODE_LENGTH
        and value.isascii()
        and value.isalpha()
    ):
        msg = f'Expected a three-letter country code, got {value!r}'
        raise exceptions.OptimValidationError(msg)
    return value.upper()


def _product_fields(
    product_name: str | None, product_category: str | None
) -> dict[str, str]:
    fields = {}
    for name, value, limit in (
        ('product_name', product_name, 255),
        ('product_category', product_category, 120),
    ):
        if value is not None:
            if not 1 <= len(value) <= limit:
                msg = f'{name} must contain between 1 and {limit} characters'
                raise exceptions.OptimValidationError(msg)
            fields[name] = value
    return fields


def _validate_pagination(page: int, per_page: int) -> None:
    if type(page) is not int or page < 1:
        msg = f'page must be at least 1; got {page}'
        raise exceptions.OptimInvalidPaginationError(msg)
    if type(per_page) is not int or not 1 <= per_page <= OPTIM_MAX_PER_PAGE:
        msg = (
            f'per_page must be between 1 and {OPTIM_MAX_PER_PAGE}; '
            f'got {per_page}'
        )
        raise exceptions.OptimInvalidPaginationError(msg)


def _page_params(
    page: int,
    per_page: int,
    order_by: str | None,
    order_by_direction: Literal['asc', 'desc'],
) -> dict[str, str]:
    _validate_pagination(page, per_page)
    params = {'page': str(page), 'per_page': str(per_page)}
    if order_by is not None:
        params['order_by'] = order_by
    if order_by is not None or order_by_direction != 'desc':
        params['order_by_direction'] = order_by_direction
    return params


def _validate_price(value: float) -> None:
    if isinstance(value, bool) or not isfinite(value) or value < 0:
        msg = f'price must be greater than or equal to 0; got {value}'
        raise exceptions.OptimInvalidPriceError(msg)


def _validate_count(field_name: str, value: int) -> None:
    if type(value) is not int:
        msg = f'{field_name} must be an integer; got {value!r}'
        raise exceptions.OptimInvalidCountError(msg)
    if value < 0:
        msg = f'{field_name} must be greater than or equal to 0; got {value}'
        raise exceptions.OptimInvalidCountError(msg)


def _validate_percent_assigned_variant(value: float) -> None:
    if (
        isinstance(value, bool)
        or not isfinite(value)
        or value < OPTIM_MIN_PERCENT_ASSIGNED_VARIANT
        or value > OPTIM_MAX_PERCENT_ASSIGNED_VARIANT
    ):
        msg = (
            'percent_assigned_variant must be between '
            f'{OPTIM_MIN_PERCENT_ASSIGNED_VARIANT:.0f} and '
            f'{OPTIM_MAX_PERCENT_ASSIGNED_VARIANT:.0f};'
            f' got {value}'
        )
        raise exceptions.OptimInvalidPercentAssignedVariantError(msg)


def _normalize_timestamp(value: str | datetime, *, field_name: str) -> str:
    parsed: datetime
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError as exc:
            msg = (
                f'{field_name} must be a valid ISO 8601 datetime string '
                f'or datetime object; got {value!r}'
            )
            raise exceptions.OptimInvalidTimestampError(msg) from exc
    else:
        parsed = value

    if parsed.tzinfo is None:
        msg = f'{field_name} must include timezone information; got {value!r}'
        raise exceptions.OptimInvalidTimestampError(msg)

    return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


def create_product(
    client: Client,
    product_name: str,
    product_category: str,
) -> OptimProduct:
    """Create a product for FairX price optimization."""
    path = '/v1/optim/products'
    response = client.http_client.post(
        path,
        json=_product_fields(product_name, product_category),
    )
    _check_response(response)
    return OptimProduct.model_validate(response.json()['result'])


def list_products_page(  # noqa: PLR0913
    client: Client,
    *,
    page: int = 1,
    per_page: int = 20,
    product_category: str | None = None,
    search: str | None = None,
    order_by: Literal[
        'product_name', 'product_category', 'created_at', 'updated_at'
    ]
    | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> OptimPage[OptimProduct]:
    """Fetch one page of products with its pagination metadata."""
    path = '/v1/optim/products'
    params = _page_params(page, per_page, order_by, order_by_direction)
    if product_category is not None:
        params.update(_product_fields(None, product_category))
    if search is not None:
        params['search'] = search
    response = client.http_client.get(path, params=params)
    _check_response(response)
    return OptimPage[OptimProduct].model_validate(response.json())


def list_products(  # noqa: PLR0913
    client: Client,
    *,
    page: int = 1,
    per_page: int = 20,
    product_category: str | None = None,
    search: str | None = None,
    order_by: Literal[
        'product_name', 'product_category', 'created_at', 'updated_at'
    ]
    | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> list[OptimProduct]:
    """Return the products on the requested page."""
    return list_products_page(
        client,
        page=page,
        per_page=per_page,
        product_category=product_category,
        search=search,
        order_by=order_by,
        order_by_direction=order_by_direction,
    ).result


def get_product(client: Client, product_id: str) -> OptimProduct:
    """Retrieve an Optim product by its FairX product ID."""
    path = _product_path(product_id)
    response = client.http_client.get(path)
    _check_response(response)
    return OptimProduct.model_validate(response.json()['result'])


def update_product(
    client: Client,
    product_id: str,
    *,
    product_name: str | None = None,
    product_category: str | None = None,
) -> OptimProduct:
    """Update the provided fields of an Optim product."""
    path = _product_path(product_id)
    body = _product_fields(product_name, product_category)
    response = client.http_client.put(path, json=body)
    _check_response(response)
    return OptimProduct.model_validate(response.json()['result'])


def delete_product(client: Client, product_id: str) -> None:
    """Delete an Optim product by its FairX product ID."""
    path = _product_path(product_id)
    response = client.http_client.delete(path)
    _check_response(response)


def create_historical_price(  # noqa: PLR0913
    client: Client,
    product_id: str,
    price: float,
    country_code: str,
    *,
    start_date: str | datetime,
    percent_assigned_variant: float,
    impression_count: int | None = None,
    sales_count: int | None = None,
) -> HistoricalPricePoint:
    """Create a price record; omit counts unless they are known."""
    _validate_price(price)
    if impression_count is not None:
        _validate_count('impression_count', impression_count)
    if sales_count is not None:
        _validate_count('sales_count', sales_count)
    _validate_percent_assigned_variant(percent_assigned_variant)
    path = f'{_product_path(product_id)}/historical-prices'
    body = {
        'price': price,
        'country_code': _country_code(country_code),
        'start_date': _normalize_timestamp(
            start_date, field_name='start_date'
        ),
        'percent_assigned_variant': percent_assigned_variant,
    }
    if impression_count is not None:
        body['impression_count'] = impression_count
    if sales_count is not None:
        body['sales_count'] = sales_count
    response = client.http_client.post(path, json=body)
    _check_response(response)
    return HistoricalPricePoint.model_validate(response.json()['result'])


def list_historical_prices_page(  # noqa: PLR0913
    client: Client,
    product_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
    order_by: Literal['start_date', 'updated_at', 'price'] | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> OptimPage[HistoricalPricePoint]:
    """Fetch one page of historical prices with its pagination metadata."""
    path = f'{_product_path(product_id)}/historical-prices'
    params = _page_params(page, per_page, order_by, order_by_direction)
    if country_code is not None:
        params['country_code'] = _country_code(country_code)
    response = client.http_client.get(path, params=params)
    _check_response(response)
    return OptimPage[HistoricalPricePoint].model_validate(response.json())


def list_historical_prices(  # noqa: PLR0913
    client: Client,
    product_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
    order_by: Literal['start_date', 'updated_at', 'price'] | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> list[HistoricalPricePoint]:
    """Return the historical prices on the requested page."""
    return list_historical_prices_page(
        client,
        product_id,
        page=page,
        per_page=per_page,
        country_code=country_code,
        order_by=order_by,
        order_by_direction=order_by_direction,
    ).result


def get_historical_price(
    client: Client,
    product_id: str,
    price_id: str,
) -> HistoricalPricePoint:
    """Retrieve an Optim historical price record."""
    path = _historical_price_path(product_id, price_id)
    response = client.http_client.get(path)
    _check_response(response, exceptions.OptimHistoricalPriceNotFoundError)
    return HistoricalPricePoint.model_validate(response.json()['result'])


def update_historical_price(  # noqa: PLR0913
    client: Client,
    product_id: str,
    price_id: str,
    *,
    price: float | None = None,
    country_code: str | None = None,
    impression_count: int | None = None,
    sales_count: int | None = None,
    start_date: str | datetime | None = None,
    percent_assigned_variant: float | None = None,
) -> HistoricalPricePoint:
    """Update fields on an Optim historical price record."""
    path = _historical_price_path(product_id, price_id)
    body: dict[str, object] = {}
    if price is not None:
        _validate_price(price)
        body['price'] = price
    if country_code is not None:
        body['country_code'] = _country_code(country_code)
    if impression_count is not None:
        _validate_count('impression_count', impression_count)
        body['impression_count'] = impression_count
    if sales_count is not None:
        _validate_count('sales_count', sales_count)
        body['sales_count'] = sales_count
    if start_date is not None:
        body['start_date'] = _normalize_timestamp(
            start_date, field_name='start_date'
        )
    if percent_assigned_variant is not None:
        _validate_percent_assigned_variant(percent_assigned_variant)
        body['percent_assigned_variant'] = percent_assigned_variant
    response = client.http_client.put(path, json=body)
    _check_response(response, exceptions.OptimHistoricalPriceNotFoundError)
    return HistoricalPricePoint.model_validate(response.json()['result'])


def delete_historical_price(
    client: Client,
    product_id: str,
    price_id: str,
) -> None:
    """Delete an Optim historical price record."""
    path = _historical_price_path(product_id, price_id)
    response = client.http_client.delete(path)
    _check_response(response, exceptions.OptimHistoricalPriceNotFoundError)


def list_recommendations_page(  # noqa: PLR0913
    client: Client,
    product_id: str,
    *,
    page: int = 1,
    per_page: int = 20,
    country_code: str | None = None,
    order_by: Literal['updated_at', 'country_code', 'price_recommendation']
    | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> OptimPage[PriceRecommendation]:
    """Fetch one page of recommendations with its pagination metadata."""
    path = f'{_product_path(product_id)}/recommendations'
    params = _page_params(page, per_page, order_by, order_by_direction)
    if country_code is not None:
        params['country_code'] = _country_code(country_code)
    response = client.http_client.get(path, params=params)
    _check_response(response)
    return OptimPage[PriceRecommendation].model_validate(response.json())


def get_recommendations(
    client: Client,
    product_id: str,
    *,
    country_code: str | None = None,
    order_by: Literal['updated_at', 'country_code', 'price_recommendation']
    | None = None,
    order_by_direction: Literal['asc', 'desc'] = 'desc',
) -> list[PriceRecommendation]:
    """Fetch every page matching the recommendation filters."""
    recommendations = []
    page = 1
    while True:
        batch = list_recommendations_page(
            client,
            product_id,
            page=page,
            per_page=OPTIM_MAX_PER_PAGE,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )
        info = batch.result_info
        if info.page != page or info.count != len(batch.result):
            msg = 'FairX returned inconsistent recommendation page metadata'
            raise exceptions.OptimError(msg)
        recommendations.extend(batch.result)
        if len(recommendations) >= info.total_count:
            return recommendations
        if not batch.result:
            msg = 'FairX returned an empty page before total_count was reached'
            raise exceptions.OptimError(msg)
        page += 1


def get_recommendation(
    client: Client,
    product_id: str,
    country_code: str,
) -> PriceRecommendation:
    """Retrieve a country-specific FairX price recommendation."""
    country = _country_code(country_code)
    path = f'{_product_path(product_id)}/recommendations/{country}'
    response = client.http_client.get(path)
    _check_response(response, exceptions.OptimRecommendationNotFoundError)
    return PriceRecommendation.model_validate(response.json()['result'])


def get_recommendations_for_countries(
    client: Client,
    product_id: str,
    country_codes: list[str],
) -> dict[str, PriceRecommendation]:
    """Retrieve the current recommendation for each country code."""
    countries = dict.fromkeys(_country_code(code) for code in country_codes)
    return {
        country_code: client.optim_get_recommendation(product_id, country_code)
        for country_code in countries
    }


if TYPE_CHECKING:
    import sys

    from collections.abc import Sequence

    import stripe

    from niquests import Response
    from stripe.params import PriceUpdateParamsCurrencyOptions
    from stripe.params.checkout import SessionCreateParamsLineItem

    from fairx.client import Client
    from fairx.models import ProductMapping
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
    currency = country_to_currency_code(country_code)
    if currency in {'bgn', 'hrk'}:
        msg = f'Stripe no longer accepts {currency.upper()} payments'
        raise exceptions.OptimInvalidPriceError(msg)
    return currency


class StripeOptimAdapter:
    """Stripe implementation of the FairX pricing provider interface."""

    def __init__(self, api_key: str | None) -> None:
        """Create an adapter backed by the configured Stripe client."""
        from fairx.stripe import get_stripe_client  # noqa: PLC0415

        self._stripe_client = get_stripe_client(api_key)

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
        prices = self._stripe_client.v1.prices
        current = prices.retrieve(provider_price_id)
        if not current.active:
            msg = f'Stripe Price {provider_price_id} is archived'
            raise exceptions.OptimInvalidPriceError(msg)
        stripe_currency_options: dict[
            str, PriceUpdateParamsCurrencyOptions
        ] = {}
        for option in currency_options:
            if option.currency == current.currency:
                amount = current.unit_amount_decimal
                if amount is None:
                    amount = current.unit_amount
                if amount != option.stripe_unit_amount:
                    msg = (
                        f'Create a replacement Stripe Price to change the '
                        f'default {current.currency.upper()} amount on '
                        f'{provider_price_id}.'
                    )
                    raise exceptions.OptimPriceReplacementRequiredError(msg)
            else:
                stripe_currency_options[option.currency] = {
                    'unit_amount': option.stripe_unit_amount
                }
        if stripe_currency_options:
            prices.update(
                provider_price_id,
                {'currency_options': stripe_currency_options},
            )

    def checkout(
        self,
        priced_items: list[tuple[CheckoutItem, PriceRecommendation]],
        options: CheckoutCreateParams,
    ) -> stripe.checkout.Session:
        """Create a Stripe checkout session priced by FairX."""
        from fairx.stripe import (  # noqa: PLC0415
            format_amount_for_stripe,
            submit_checkout_session,
        )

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
    from fairx.stripe import (  # noqa: PLC0415
        format_amount_for_stripe,
        resolve_amounts,
    )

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


def preview_stripe_prices(
    recommendations: list[PriceRecommendation],
) -> list[StripeCurrencyOptionCandidate]:
    """Resolve caller-held recommendations into reviewable candidates."""
    return _resolve_recommendations_for_stripe(recommendations)


def _validated_candidates(
    candidates: list[StripeCurrencyOptionCandidate],
) -> list[StripeCurrencyOptionCandidate]:
    """Check the entire reviewed batch before making any external write."""
    from fairx.stripe import stripe_charge_increment  # noqa: PLC0415

    currencies = [candidate.currency.lower() for candidate in candidates]
    if not candidates or len(currencies) != len(set(currencies)):
        msg = 'Pass at least one candidate with unique currencies'
        raise ValueError(msg)
    product_ids = {_uuid_segment(item.product_id) for item in candidates}
    if len(product_ids) != 1:
        msg = 'All candidates must belong to one FairX product'
        raise ValueError(msg)

    product_id = product_ids.pop()
    validated = []
    for candidate, currency in zip(candidates, currencies, strict=True):
        _validate_price(candidate.recommended_price)
        amount = candidate.stripe_unit_amount
        _validate_count('stripe_unit_amount', amount)
        increment = stripe_charge_increment(currency)
        if amount % increment:
            msg = (
                f'Stripe requires {currency.upper()} unit amounts '
                f'to be multiples of {increment}; preview the price again'
            )
            raise exceptions.OptimInvalidPriceError(msg)
        countries = [_country_code(code) for code in candidate.countries]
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


def apply_stripe_prices(
    client: Client,
    stripe_price_id: str,
    approved_candidates: list[StripeCurrencyOptionCandidate],
    *,
    percent_assigned_variant: float = 100.0,
) -> list[HistoricalPricePoint]:
    """Apply approved Stripe prices, then record them in FairX history."""
    publication = publish_stripe_prices(
        client,
        stripe_price_id,
        approved_candidates,
        percent_assigned_variant=percent_assigned_variant,
    )
    try:
        return record_published_prices(client, publication)
    except Exception as error:
        raise exceptions.OptimPublicationHistoryError(publication) from error


def publish_stripe_prices(
    client: Client,
    stripe_price_id: str,
    approved_candidates: list[StripeCurrencyOptionCandidate],
    *,
    percent_assigned_variant: float = 100.0,
) -> OptimPricePublication:
    """Publish once and capture the effective time for every country."""
    from fairx.stripe import parse_amount_from_stripe  # noqa: PLC0415

    _validate_percent_assigned_variant(percent_assigned_variant)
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
    StripeOptimAdapter(client.settings.stripe_api_key).apply(
        candidates, provider_price_id=stripe_price_id
    )
    return OptimPricePublication(
        product_id=candidates[0].product_id,
        published_at=datetime.now(timezone.utc),
        percent_assigned_variant=percent_assigned_variant,
        prices=tuple(prices),
    )


def record_published_prices(
    client: Client, publication: OptimPricePublication
) -> list[HistoricalPricePoint]:
    """Record each country at the original publication time."""
    records = []
    for price in publication.prices:
        existing = _find_published_price(client, publication, price)
        if existing is None:
            existing = client.optim_create_historical_price(
                publication.product_id,
                price.price,
                price.country_code,
                publication.published_at,
                publication.percent_assigned_variant,
            )
        records.append(existing)
    return records


def _find_published_price(
    client: Client,
    publication: OptimPricePublication,
    price: PublishedCountryPrice,
) -> HistoricalPricePoint | None:
    """Find this publication even after later prices have been recorded."""
    # FairX sorts ISO timestamps as text. Optional fractional digits can
    # place an earlier observation first within the same UTC second.
    second_start = publication.published_at.replace(microsecond=0)
    page = 1
    per_page = 1
    while True:
        points = client.optim_list_historical_prices(
            publication.product_id,
            page=page,
            per_page=per_page,
            country_code=price.country_code,
            order_by='start_date',
            order_by_direction='desc',
        )
        for point in points:
            if point.start_date < second_start:
                return None
            if (
                point.start_date == publication.published_at
                and point.price == price.price
                and point.country_code == price.country_code
                and point.percent_assigned_variant
                == publication.percent_assigned_variant
            ):
                return point
        if len(points) < per_page:
            return None
        # A delayed retry may have to look beyond the latest observation.
        if per_page == 1:
            per_page = OPTIM_MAX_PER_PAGE
        else:
            page += 1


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


def stripe_create_checkout_session(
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

    country = cart.country_code
    _stripe_currency_for_country(country)
    adapter = StripeOptimAdapter(client.settings.stripe_api_key)

    recommendations: dict[str, PriceRecommendation] = {}
    for item in cart.items:
        product_id = item.fairx_product_id
        if product_id in recommendations:
            continue
        try:
            recommendations[product_id] = client.optim_get_recommendation(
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


def create_product_from_stripe(
    client: Client,
    stripe_product_id: str,
    product_category: str,
    *,
    product_name: str,
) -> OptimProduct:
    """Verify the Stripe product and register merchant-supplied details."""
    from fairx.stripe import get_stripe_client  # noqa: PLC0415

    stripe_client = get_stripe_client(client.settings.stripe_api_key)
    stripe_client.v1.products.retrieve(stripe_product_id)
    return client.optim_create_product(product_name, product_category)
