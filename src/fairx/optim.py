"""FairX Price Optimization integration"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Literal

from niquests import HTTPError

from fairx import exceptions
from fairx._http import error_message
from fairx._optim_validation import (
    normalise_country_code,
    uuid_segment,
    validate_count,
    validate_percent_assigned_variant,
    validate_price,
)
from fairx.exceptions import OptimProductNotFoundError
from fairx.models import (
    HistoricalPricePoint,
    OptimPage,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
    PublishedCountryPrice,
)

if TYPE_CHECKING:
    from niquests import Response

    from fairx.client import Client


OPTIM_MAX_PER_PAGE = 100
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
            if error_message(response) == 'Missing API key':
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
                error_message(response) or 'Invalid Optim request'
            ) from error
        if status == HTTP_STATUS_SERVICE_UNAVAILABLE:
            raise exceptions.OptimServiceUnavailableError(
                error_message(response) or 'Optim service unavailable'
            ) from error
        raise


def _product_path(product_id: str) -> str:
    return f'/v1/optim/products/{uuid_segment(product_id)}'


def _historical_price_path(product_id: str, price_id: str) -> str:
    collection = f'{_product_path(product_id)}/historical-prices'
    return f'{collection}/{uuid_segment(price_id)}'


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
    start_date: str | datetime,
    percent_assigned_variant: float,
    *,
    impression_count: int | None = None,
    sales_count: int | None = None,
) -> HistoricalPricePoint:
    """Create a price record; omit counts unless they are known."""
    validate_price(price)
    if impression_count is not None:
        validate_count('impression_count', impression_count)
    if sales_count is not None:
        validate_count('sales_count', sales_count)
    validate_percent_assigned_variant(percent_assigned_variant)
    path = f'{_product_path(product_id)}/historical-prices'
    body = {
        'price': price,
        'country_code': normalise_country_code(country_code),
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
        params['country_code'] = normalise_country_code(country_code)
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
        validate_price(price)
        body['price'] = price
    if country_code is not None:
        body['country_code'] = normalise_country_code(country_code)
    if impression_count is not None:
        validate_count('impression_count', impression_count)
        body['impression_count'] = impression_count
    if sales_count is not None:
        validate_count('sales_count', sales_count)
        body['sales_count'] = sales_count
    if start_date is not None:
        body['start_date'] = _normalize_timestamp(
            start_date, field_name='start_date'
        )
    if percent_assigned_variant is not None:
        validate_percent_assigned_variant(percent_assigned_variant)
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
        params['country_code'] = normalise_country_code(country_code)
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
    country = normalise_country_code(country_code)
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
    countries = dict.fromkeys(
        normalise_country_code(code) for code in country_codes
    )
    return {
        country_code: client.optim.get_recommendation(product_id, country_code)
        for country_code in countries
    }


def record_published_prices(
    client: Client, publication: OptimPricePublication
) -> list[HistoricalPricePoint]:
    """Record each country at the original publication time."""
    records = []
    for price in publication.prices:
        existing = _find_published_price(client, publication, price)
        if existing is None:
            existing = client.optim.create_historical_price(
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
        points = client.optim.list_historical_prices(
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


class OptimOperations:
    """FairX product, historical price, and recommendation operations."""

    def __init__(self, client: Client) -> None:
        """Bind this namespace to the parent client's operations."""
        self.create_product = client.optim_create_product
        self.list_products_page = client.optim_list_products_page
        self.list_products = client.optim_list_products
        self.get_product = client.optim_get_product
        self.update_product = client.optim_update_product
        self.delete_product = client.optim_delete_product
        self.create_historical_price = client.optim_create_historical_price
        self.list_historical_prices_page = (
            client.optim_list_historical_prices_page
        )
        self.list_historical_prices = client.optim_list_historical_prices
        self.get_historical_price = client.optim_get_historical_price
        self.update_historical_price = client.optim_update_historical_price
        self.delete_historical_price = client.optim_delete_historical_price
        self.list_recommendations_page = client.optim_list_recommendations_page
        self.get_recommendations = client.optim_get_recommendations
        self.get_recommendation = client.optim_get_recommendation
        self.get_recommendations_for_countries = (
            client.optim_get_recommendations_for_countries
        )
        self.record_published_prices = client.optim_record_published_prices
