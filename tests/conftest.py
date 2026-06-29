"""Test fixtures that start stripe-mock and configure the stripe SDK"""
#Move these into stripe_mocks instead!

import pytest
import stripe

from .fairx_mocks import (
    mock_fairx_api,
    mock_fairx_api_eur_group,
    mock_fairx_api_same_currency,
)
from .stripe_mocks import capture_stripe_modify_calls


@pytest.fixture(scope='session')
def stripe_mock_base_url() -> str:
    """Return the base URL for stripe-mock"""
    # start stripe-mock here
    return "http://127.0.0.1:12111"

@pytest.fixture(autouse=True)
def configure_stripe_sdk(
    stripe_mock_base_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Configure stripe SDK to use stripe-mock for tests"""
    monkeypatch.setattr(stripe, 'api_key', "sk_test_123")
    monkeypatch.setattr(stripe, 'api_base', stripe_mock_base_url)

    yield

    monkeypatch.setattr(stripe, "api_base", "https://api.stripe.com")
