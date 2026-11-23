"""Optim HTTP contract tests using the core SDK."""

import niquests_mock
import pytest

from fairx import Client, exceptions
from tests.optim_test_fixtures import (
    BASE,
    HISTORICAL_PRICE_DATA,
    PRICE_ID,
    PRODUCT_ID,
    RECOMMENDATION_DEU,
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
            PRODUCT_ID, PRICE_ID, sales_count=count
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
