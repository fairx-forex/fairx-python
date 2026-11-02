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
            'rawValue': '925.00',
            'roundedValue': '925.00',
            'formattedValue': '€925.00',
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

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/10.0/DEU'
    ).respond(
        json={
            'success': True,
            'rawValue': '9.25',
            'roundedValue': '9',
            'formattedValue': '€9.25',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/10.0/CAN'
    ).respond(
        json={
            'success': True,
            'rawValue': '13.6153',
            'roundedValue': '14',
            'formattedValue': 'CA$13.62',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/USA/20.0/CAN'
    ).respond(
        json={
            'success': True,
            'rawValue': '27.2306',
            'roundedValue': '27',
            'formattedValue': 'CA$27.23',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/JPN/1000.0/KOR'
    ).respond(
        json={
            'success': True,
            'rawValue': '9000',
            'roundedValue': '9000',
            'formattedValue': '₩9,000',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/ISL/5.0/USA'
    ).respond(
        json={
            'success': True,
            'rawValue': '4',
            'roundedValue': '4',
            'formattedValue': '$4.00',
        },
        status_code=200,
    )

    niquests_mock.get(
        'https://api.fairx.forex/v1/convert/UGA/5.0/USA'
    ).respond(
        json={
            'success': True,
            'rawValue': '4',
            'roundedValue': '4',
            'formattedValue': '$4.00',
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
