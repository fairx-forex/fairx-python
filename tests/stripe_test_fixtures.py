"""Shared Stripe test fixtures for Stripe-related unit tests."""

from typing import Any

import pytest
import stripe


@pytest.fixture(autouse=True)
def configure_stripe_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reset Stripe SDK globals used by unit tests."""
    monkeypatch.setattr(stripe, 'default_http_client', None)

    class FakeStripePricesService:
        """Route client-based price updates through the legacy test seam."""

        @staticmethod
        def retrieve(price_id: str) -> stripe.Price:
            return stripe.Price.construct_from(
                {
                    'id': price_id,
                    'active': True,
                    'currency': 'gbp',
                    'unit_amount': 2000,
                    'unit_amount_decimal': '2000',
                },
                'sk_test',
            )

        @staticmethod
        def update(price_id: str, params: dict[str, Any]) -> object:
            return stripe.Price.modify(price_id, **params)

    class FakeStripeCheckoutSessionsService:
        """Route client checkout creation through the legacy test seam."""

        @staticmethod
        def create(params: dict[str, Any]) -> object:
            return stripe.checkout.Session.create(**params)

    class FakeStripeClient:
        """Minimal Stripe client used by unit tests."""

        def __init__(self, *_: object, **__: object) -> None:
            self.v1 = self
            self.prices = FakeStripePricesService()
            self.checkout = type(
                'FakeStripeCheckoutService',
                (),
                {'sessions': FakeStripeCheckoutSessionsService()},
            )()

    monkeypatch.setattr(stripe, 'StripeClient', FakeStripeClient)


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


@pytest.fixture
def capture_stripe_checkout_create_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict[str, object]]:
    """Capture Stripe checkout creation payloads for assertions."""
    calls: list[dict[str, object]] = []

    def fake_create(**kwargs: object) -> dict[str, object]:
        calls.append(kwargs)
        return {'id': 'cs_test_123', **kwargs}

    monkeypatch.setattr(stripe.checkout.Session, 'create', fake_create)
    return calls
