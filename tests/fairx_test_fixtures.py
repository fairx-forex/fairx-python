"""Shared FairX API fixtures for test modules."""

import pytest
import respx

from httpx import Response


@pytest.fixture
def mock_fairx_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock FairX API responses for standard success scenarios"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/DEU').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '850.00',
                'roundedValue': '850.00',
                'formattedValue': '€850.00',
            },
            status_code=200,
        )
    )

    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/CAN').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '1361.53',
                'roundedValue': '1361.53',
                'formattedValue': 'CA$1361.53',
            },
            status_code=200,
        )
    )
    return respx_mock


@pytest.fixture
def mock_fairx_api_eur_group(
    respx_mock: respx.MockRouter,
) -> respx.MockRouter:
    """Mock FairX API responses for EUR-zone countries"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/DEU').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '925.00',
                'roundedValue': '925.00',
                'formattedValue': '€925.00',
            },
            status_code=200,
        )
    )
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/FRA').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '918.00',
                'roundedValue': '918.00',
                'formattedValue': '€918.00',
            },
            status_code=200,
        )
    )
    return respx_mock


@pytest.fixture
def mock_fairx_api_same_currency(
    respx_mock: respx.MockRouter,
) -> respx.MockRouter:
    """Mock FairX API response for a same-currency collision (both USD)"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/ECU').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '740.00',
                'roundedValue': '740.00',
                'formattedValue': '$740.00',
            },
            status_code=200,
        )
    )
    return respx_mock
