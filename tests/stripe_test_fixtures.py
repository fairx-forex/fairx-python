"""Shared Stripe test fixtures for Stripe-related unit tests."""

import pytest
import stripe


@pytest.fixture(autouse=True)
def configure_stripe_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reset Stripe SDK globals used by unit tests."""
    monkeypatch.setattr(stripe, 'default_http_client', None)


@pytest.fixture
def capture_stripe_modify_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict[str, object]]:
    """Capture Stripe price updates so tests can assert on the payload."""
    calls: list[dict[str, object]] = []

    def fake_modify(price_id: str, **kwargs: object) -> dict[str, object]:
        calls.append({'price_id': price_id, **kwargs})
        return {'id': price_id, 'currency_options': kwargs['currency_options']}

    monkeypatch.setattr(stripe.Price, 'modify', fake_modify)
    return calls
