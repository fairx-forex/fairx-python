"""Optim HTTP contract tests using the core SDK."""

import niquests_mock
import pytest

from niquests import HTTPError

from fairx import Client, exceptions
from tests.optim_test_fixtures import (
    BASE,
    HISTORICAL_PRICE_DATA,
    PRICE_ID,
    PRODUCT_DATA,
    PRODUCT_ID,
    RECOMMENDATION_DEU,
    optim_page,
)


@pytest.fixture
def client() -> Client:
    return Client(api_key='test_key')


@pytest.mark.parametrize('value', ['', 'a' * 256])
def test_product_name_bounds(client: Client, value: str) -> None:
    with pytest.raises(exceptions.OptimValidationError, match='product_name'):
        client.optim_create_product(value, 'Software')


@pytest.mark.parametrize('value', ['', 'a' * 121])
def test_product_category_bounds(client: Client, value: str) -> None:
    with pytest.raises(exceptions.OptimValidationError, match='category'):
        client.optim_update_product(PRODUCT_ID, product_category=value)
    with pytest.raises(exceptions.OptimValidationError, match='category'):
        client.optim_list_products(product_category=value)


def test_path_parameters_must_be_valid(client: Client) -> None:
    with pytest.raises(exceptions.OptimValidationError, match='UUID'):
        client.optim_delete_product('invalid')
    with pytest.raises(exceptions.OptimValidationError, match='UUID'):
        client.optim_get_historical_price(PRODUCT_ID, 'invalid')
    with pytest.raises(exceptions.OptimValidationError, match='country code'):
        client.optim_get_recommendation(PRODUCT_ID, 'DE')


@pytest.mark.parametrize('count', [True, 1.5])
def test_counts_must_be_integers(client: Client, count: object) -> None:
    with pytest.raises(exceptions.OptimInvalidCountError):
        client.optim_update_historical_price(
            PRODUCT_ID,
            PRICE_ID,
            sales_count=count,  # ty: ignore[invalid-argument-type]
        )


def test_country_codes_are_canonical_on_the_wire(
    client: Client, niquests_mock: niquests_mock.MockRouter
) -> None:
    url = f'{BASE}/v1/optim/products/{PRODUCT_ID}'
    niquests_mock.get(f'{url}/recommendations/DEU').respond(
        json={'success': True, 'result': RECOMMENDATION_DEU}
    )
    niquests_mock.put(
        f'{url}/historical-prices/{PRICE_ID}', json={'country_code': 'USA'}
    ).respond(json={'success': True, 'result': HISTORICAL_PRICE_DATA})
    client.optim_get_recommendation(PRODUCT_ID, 'deu')
    client.optim_update_historical_price(
        PRODUCT_ID, PRICE_ID, country_code='usa'
    )


def test_each_collection_exposes_page_metadata_and_independent_sort(
    client: Client, niquests_mock: niquests_mock.MockRouter
) -> None:
    products = f'{BASE}/v1/optim/products'
    product = f'{products}/{PRODUCT_ID}'
    query = '?page=2&per_page=1&order_by_direction=asc'
    niquests_mock.get(f'{products}{query}&search=Plan').respond(
        json=optim_page([PRODUCT_DATA], page=2, per_page=1, total=7)
    )
    for path, row in (
        ('historical-prices', HISTORICAL_PRICE_DATA),
        ('recommendations', RECOMMENDATION_DEU),
    ):
        niquests_mock.get(f'{product}/{path}{query}&country_code=DEU').respond(
            json=optim_page([row], page=2, per_page=1, total=7)
        )
    products_page = client.optim_list_products_page(
        page=2, per_page=1, search='Plan', order_by_direction='asc'
    )
    history_page = client.optim_list_historical_prices_page(
        PRODUCT_ID,
        page=2,
        per_page=1,
        country_code='deu',
        order_by_direction='asc',
    )
    recommendations_page = client.optim_list_recommendations_page(
        PRODUCT_ID,
        page=2,
        per_page=1,
        country_code='deu',
        order_by_direction='asc',
    )
    assert products_page.result[0].product_name == 'Pro Plan'
    assert history_page.result[0].price_id == PRICE_ID
    assert recommendations_page.result[0].country_code == 'DEU'
    for batch in (products_page, history_page, recommendations_page):
        assert batch.result_info.model_dump() == {
            'page': 2,
            'per_page': 1,
            'count': 1,
            'total_count': 7,
        }


def test_empty_recommendations_page_before_total_is_an_error(
    client: Client, niquests_mock: niquests_mock.MockRouter
) -> None:
    url = f'{BASE}/v1/optim/products/{PRODUCT_ID}/recommendations'
    niquests_mock.get(f'{url}?page=1&per_page=100').respond(
        json=optim_page([], per_page=100, total=1)
    )
    with pytest.raises(exceptions.OptimError, match='empty page'):
        client.optim_get_recommendations(PRODUCT_ID)


@pytest.mark.parametrize(
    ('status', 'body', 'error_type', 'message'),
    [
        (
            400,
            {'errors': [{'code': 7001, 'message': 'Invalid country code'}]},
            exceptions.OptimValidationError,
            'Invalid country code',
        ),
        (402, {}, exceptions.OptimEntitlementRequiredError, 'entitlement'),
        (
            503,
            {'error': 'Credential store unavailable'},
            exceptions.OptimServiceUnavailableError,
            'Credential store unavailable',
        ),
    ],
)
def test_api_errors_keep_the_http_response(
    client: Client,
    niquests_mock: niquests_mock.MockRouter,
    status: int,
    body: dict,
    error_type: type[exceptions.OptimError],
    message: str,
) -> None:
    niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
        status_code=status, json=body
    )
    with pytest.raises(error_type, match=message) as exc:
        client.optim_get_product(PRODUCT_ID)
    assert isinstance(exc.value.__cause__, HTTPError)
    assert exc.value.__cause__.response is not None
    assert exc.value.__cause__.response.status_code == status
