"""Shared Stripe mock fixtures for testing."""

import pytest
import stripe


@pytest.fixture
def capture_stripe_modify_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Capture Stripe price updates so tests can assert on the payload."""
    calls: list[dict[str, object]] = []

    def fake_modify(price_id: str, **kwargs: object) -> dict[str, object]:
        calls.append({'price_id': price_id, **kwargs})
        return {'id': price_id, 'currency_options': kwargs['currency_options']}

    monkeypatch.setattr(stripe.Price, 'modify', fake_modify)
    return calls
