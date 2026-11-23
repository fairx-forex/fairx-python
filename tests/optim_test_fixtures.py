"""Shared optim API fixtures for test modules."""

import niquests_mock
import pytest

BASE = 'https://api.fairx.forex'

PRODUCT_ID = '7f3a1234-0000-4000-a000-000000000001'
PRICE_ID = '7f3a1234-0000-4000-a000-000000000002'
CUSTOMER_ID = '7f3a1234-0000-4000-a000-000000000003'

PRODUCT_DATA: dict = {
    'customer_id': CUSTOMER_ID,
    'product_id': PRODUCT_ID,
    'product_name': 'Pro Plan',
    'product_category': 'SaaS',
    'created_at': '2024-01-01T00:00:00+00:00',
    'updated_at': '2024-01-01T00:00:00+00:00',
}

HISTORICAL_PRICE_DATA: dict = {
    'customer_id': CUSTOMER_ID,
    'product_id': PRODUCT_ID,
    'price_id': PRICE_ID,
    'price': 29.99,
    'country_code': 'USA',
    'impression_count': 0,
    'sales_count': 0,
    'start_date': '2024-01-01T00:00:00+00:00',
    'percent_assigned_variant': 100.0,
    'created_at': '2024-01-01T00:00:00+00:00',
    'updated_at': '2024-01-01T00:00:00+00:00',
}

RECOMMENDATION_DEU: dict = {
    'customer_id': CUSTOMER_ID,
    'product_id': PRODUCT_ID,
    'country_code': 'DEU',
    'price_recommendation': 25.00,
    'updated_at': '2024-01-01T00:00:00+00:00',
    'latest_historical_data_ts': '2024-01-01T00:00:00+00:00',
}

RECOMMENDATION_USA: dict = {
    'customer_id': CUSTOMER_ID,
    'product_id': PRODUCT_ID,
    'country_code': 'USA',
    'price_recommendation': 29.99,
    'updated_at': '2024-01-01T00:00:00+00:00',
    'latest_historical_data_ts': '2024-01-01T00:00:00+00:00',
}


def optim_page(
    rows: list[dict],
    *,
    page: int = 1,
    per_page: int = 20,
    total: int | None = None,
) -> dict:
    return {
        'success': True,
        'result': rows,
        'result_info': {
            'page': page,
            'per_page': per_page,
            'count': len(rows),
            'total_count': len(rows) if total is None else total,
        },
    }


@pytest.fixture
def mock_optim_api(
    niquests_mock: niquests_mock.MockRouter,
) -> niquests_mock.MockRouter:
    """Mock all optim CRUD endpoints for standard success scenarios."""
    products_url = f'{BASE}/v1/optim/products'
    product_url = f'{products_url}/{PRODUCT_ID}'
    hist_url = f'{product_url}/historical-prices'
    hist_item_url = f'{hist_url}/{PRICE_ID}'
    recs_url = f'{product_url}/recommendations'
    rec_deu_url = f'{recs_url}/DEU'

    niquests_mock.post(products_url).respond(
        json={'result': PRODUCT_DATA}, status_code=200
    )
    niquests_mock.get(f'{products_url}?page=1&per_page=20').respond(
        json=optim_page([PRODUCT_DATA]), status_code=200
    )
    niquests_mock.get(product_url).respond(
        json={'result': PRODUCT_DATA}, status_code=200
    )
    niquests_mock.put(product_url).respond(
        json={'result': {**PRODUCT_DATA, 'product_name': 'Updated Plan'}},
        status_code=200,
    )
    niquests_mock.delete(product_url).respond(status_code=204)

    niquests_mock.post(hist_url).respond(
        json={'result': HISTORICAL_PRICE_DATA}, status_code=200
    )
    niquests_mock.get(f'{hist_url}?page=1&per_page=20').respond(
        json=optim_page([HISTORICAL_PRICE_DATA]), status_code=200
    )
    for country_code in ('DEU', 'FRA', 'USA'):
        niquests_mock.get(
            hist_url,
            params={
                'page': '1',
                'per_page': '100',
                'country_code': country_code,
                'order_by': 'start_date',
                'order_by_direction': 'desc',
            },
        ).respond(json=optim_page([], per_page=100), status_code=200)
    niquests_mock.get(hist_item_url).respond(
        json={'result': HISTORICAL_PRICE_DATA}, status_code=200
    )
    niquests_mock.put(hist_item_url).respond(
        json={'result': {**HISTORICAL_PRICE_DATA, 'price': 34.99}},
        status_code=200,
    )
    niquests_mock.delete(hist_item_url).respond(status_code=204)

    niquests_mock.get(f'{recs_url}?page=1&per_page=100').respond(
        json={
            'success': True,
            'result': [RECOMMENDATION_DEU, RECOMMENDATION_USA],
            'result_info': {
                'count': 2,
                'page': 1,
                'per_page': 100,
                'total_count': 2,
            },
        },
        status_code=200,
    )
    niquests_mock.get(
        f'{recs_url}?page=1&per_page=100&country_code=DEU'
    ).respond(
        json={
            'success': True,
            'result': [RECOMMENDATION_DEU],
            'result_info': {
                'count': 1,
                'page': 1,
                'per_page': 100,
                'total_count': 1,
            },
        },
        status_code=200,
    )
    niquests_mock.get(rec_deu_url).respond(
        json={'result': RECOMMENDATION_DEU}, status_code=200
    )

    return niquests_mock
