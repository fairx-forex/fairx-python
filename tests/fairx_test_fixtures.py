"""Shared FairX API fixtures for test modules."""

import niquests_mock
import pytest


@pytest.fixture
def mock_fairx_api(
    niquests_mock: niquests_mock.MockRouter,
) -> niquests_mock.MockRouter:
    """Mock FairX API responses for standard success scenarios"""
    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/1000/DEU'
    ).respond(
        json={
            'success': True,
            'rawValue': '850.00',
            'roundedValue': '850.00',
            'formattedValue': '€850.00',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/1000/CAN'
    ).respond(
        json={
            'success': True,
            'rawValue': '1361.53',
            'roundedValue': '1361.53',
            'formattedValue': 'CA$1361.53',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/2000/CAN'
    ).respond(
        json={
            'success': True,
            'rawValue': '2723.06',
            'roundedValue': '2723.06',
            'formattedValue': 'CA$2723.06',
        },
        status_code=200,
    )
    return niquests_mock


@pytest.fixture
def mock_fairx_api_eur_group(
    niquests_mock: niquests_mock.MockRouter,
) -> niquests_mock.MockRouter:
    """Mock FairX API responses for EUR-zone countries"""
    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/1000/DEU'
    ).respond(
        json={
            'success': True,
            'rawValue': '925.00',
            'roundedValue': '925.00',
            'formattedValue': '€925.00',
        },
        status_code=200,
    )
    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/1000/FRA'
    ).respond(
        json={
            'success': True,
            'rawValue': '918.00',
            'roundedValue': '918.00',
            'formattedValue': '€918.00',
        },
        status_code=200,
    )
    return niquests_mock


@pytest.fixture
def mock_fairx_api_same_currency(
    niquests_mock: niquests_mock.MockRouter,
) -> niquests_mock.MockRouter:
    """Mock FairX API response for a same-currency collision (both USD)"""
    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/1000/ECU'
    ).respond(
        json={
            'success': True,
            'rawValue': '740.00',
            'roundedValue': '740.00',
            'formattedValue': '$740.00',
        },
        status_code=200,
    )
    return niquests_mock
