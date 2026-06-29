"""Shared Stripe test fixtures for Stripe-related tests."""

import shutil
import subprocess
import time

import pytest
import stripe

# TODO: Instead of calling Docker directly in fixture, do it in test harness. Look at stripe-python repo tests. 
@pytest.fixture(scope='session')
def stripe_mock_base_url() -> str:
    """Return the base URL for stripe-mock"""
    docker_path = shutil.which("docker")
    if docker_path is None:
        pytest.skip("Docker is not installed, skipping stripe-mock tests.")

    subprocess.Popen(  # noqa: S603
        [
            docker_path,
            'run',
            '--rm',
            '-it',
            '-p',
            '12111:12111',
            'stripe/stripe-mock:latest'
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2)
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

@pytest.fixture
def capture_stripe_modify_calls(
    monkeypatch: pytest.MonkeyPatch
    ) -> list[dict[str, object]]:
    """Capture Stripe price updates so tests can assert on the payload."""
    calls: list[dict[str, object]] = []

    def fake_modify(price_id: str, **kwargs: object) -> dict[str, object]:
        calls.append({'price_id': price_id, **kwargs})
        return {'id': price_id, 'currency_options': kwargs['currency_options']}

    monkeypatch.setattr(stripe.Price, 'modify', fake_modify)
    return calls
