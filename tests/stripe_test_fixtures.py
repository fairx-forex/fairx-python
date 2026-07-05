"""Shared Stripe test fixtures for Stripe-related tests."""

import shutil
import socket
import subprocess
import time

from collections.abc import Generator

import pytest
import stripe


def _wait_for_local_port(port: int, timeout_seconds: float = 5.0) -> None:
    """Poll a localhost TCP port until it is accepting connections."""
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.2)
            if sock.connect_ex(('127.0.0.1', port)) == 0:
                return
        time.sleep(0.1)

    msg = (
        f'stripe-mock did not become ready on port {port} '
        f'within {timeout_seconds} seconds.'
    )
    raise RuntimeError(msg)


@pytest.fixture(scope='session')
def stripe_mock_base_url() -> Generator[str, None, None]:
    """Start local stripe-mock binary for this test session."""
    stripe_mock_path = shutil.which('stripe-mock')
    if stripe_mock_path is None:
        pytest.skip('stripe-mock is not installed or not on PATH.')

    port = 12111

    process = subprocess.Popen(  # noqa: S603
        [stripe_mock_path, '-http-port', str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    _wait_for_local_port(port)

    try:
        yield f'http://127.0.0.1:{port}'
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)

@pytest.fixture(autouse=True)
def configure_stripe_sdk(
    stripe_mock_base_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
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
