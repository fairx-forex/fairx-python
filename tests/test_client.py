"""Test the FairX API Client"""

import subprocess
import sys

from pathlib import Path

import niquests_mock
import pytest

from niquests import HTTPError
from pydantic import ValidationError

from fairx import Client, exceptions

pytest_plugins = [
    'tests.fairx_test_fixtures',
]


@pytest.fixture
def mock_env_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mock the environment variable for API key"""
    monkeypatch.setenv('FAIRX_API_KEY', 'mock_env_api_key')


class TestClientInitialisation:
    """Tests related to client initialisation and configuration"""

    def test_client_init_with_api_key(self) -> None:
        """Validate that direct API key assignment works"""
        client = Client(api_key='test_api_key')
        assert client.settings.fairx_api_key == 'test_api_key'

    def test_client_init_with_env_var(self, mock_env_api_key: None) -> None:
        """Validate that API key from environment variable is used"""
        client = Client()
        assert client.settings.fairx_api_key == 'mock_env_api_key'

    def test_client_init_with_api_key_and_env_var(
        self,
        mock_env_api_key: None,
    ) -> None:
        """Validate that direct API keys override environment variables"""
        client = Client(api_key='test_api_key')
        assert client.settings.fairx_api_key == 'test_api_key'

    def test_client_init_without_api_key_or_env_var(self) -> None:
        """Validate that initialization without any API key errors"""
        with pytest.raises(ValidationError):
            Client()


class TestClientMethods:
    """Tests related to universal client methods and API interactions"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self, mock_env_api_key: None) -> None:
        """Create a client instance for tests"""
        self.client = Client()

    def test_convert_with_negative_amount(self) -> None:
        """Validate that negative amounts raise InvalidAmountError"""
        with pytest.raises(exceptions.InvalidAmountError) as exc_info:
            self.client.convert.amount('USA', 'GBR', -100.0)
        assert str(exc_info.value) == 'Amount must be positive'

    def test_convert_with_zero_amount(self) -> None:
        """Validate that zero amounts raise InvalidAmountError"""
        with pytest.raises(exceptions.InvalidAmountError) as exc_info:
            self.client.convert.amount('USA', 'GBR', 0.0)
        assert str(exc_info.value) == 'Amount must be positive'

    def test_convert_with_valid_input(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that valid input returns a proper ConvertResponse"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={
                'success': True,
                'rawValue': 75.26,
                'roundedValue': 75.00,
                'formattedValue': '£75.00',
            },
            status_code=200,
        )
        for operation in (
            self.client.convert.amount,
            self.client.convert_amount,
        ):
            assert operation('USA', 'GBR', 100).formatted_value == '£75.00'

    def test_convert_with_missing_api_key(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that missing API key raises MissingApiKeyError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Missing API key'},
            status_code=401,
        )
        with pytest.raises(exceptions.MissingApiKeyError):
            self.client.convert.amount('USA', 'GBR', 100)

    def test_convert_with_invalid_api_key(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that invalid API key raises InvalidApiKeyError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Invalid API key'},
            status_code=401,
        )
        with pytest.raises(exceptions.InvalidApiKeyError):
            self.client.convert.amount('USA', 'GBR', 100)

    def test_convert_with_expired_api_key(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that expired API key raises ExpiredApiKeyError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Expired API key'},
            status_code=402,
        )
        with pytest.raises(exceptions.ExpiredApiKeyError):
            self.client.convert.amount('USA', 'GBR', 100)

    def test_convert_with_rate_limit_exceeded(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that rate limit exceeded raises RateLimitExceededError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Rate limit exceeded'},
            status_code=429,
        )
        with pytest.raises(exceptions.RateLimitExceededError):
            self.client.convert.amount('USA', 'GBR', 100)

    def test_convert_with_invalid_amount(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate that invalid amount raises InvalidAmountError from API"""
        # Although the client-side validation should catch negative and zero
        # amounts, this test simulates a server-side validation error for
        # completeness, faking the response for a valid positive amount.
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Invalid amount'},
            status_code=422,
        )
        with pytest.raises(exceptions.InvalidAmountError):
            # This is a server-side validation error, so we use a valid
            # positive amount to reach the API and trigger the error.
            self.client.convert.amount('USA', 'GBR', 100)

    def test_convert_with_invalid_source_country(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate invalid source country raises InvalidSourceCountryError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/XXX/100/GBR',
        ).respond(
            json={'success': False, 'error': 'Source country not found'},
            status_code=404,
        )
        with pytest.raises(exceptions.InvalidSourceCountryError):
            self.client.convert.amount('XXX', 'GBR', 100)

    def test_convert_with_invalid_target_country(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Validate invalid target country raises InvalidTargetCountryError"""
        mock_fairx_api.get(
            f'{self.client.settings.fairx_url}v1/convert/USA/100/XXX',
        ).respond(
            json={'success': False, 'error': 'Target country not found'},
            status_code=404,
        )
        with pytest.raises(exceptions.InvalidTargetCountryError):
            self.client.convert.amount('USA', 'XXX', 100)


@pytest.mark.parametrize(
    'amount', [float('nan'), float('inf'), 10**12 + 1, True]
)
def test_invalid_amount_rejected_before_request(amount: float) -> None:
    client = Client(api_key='test')
    with pytest.raises(exceptions.InvalidAmountError):
        client.convert.amount('USA', 'GBR', amount)


@pytest.mark.parametrize(
    ('status', 'body', 'exception', 'message'),
    [
        (
            402,
            {'error': 'API billing entitlement required'},
            exceptions.EntitlementRequiredError,
            'billing entitlement',
        ),
        (
            400,
            {'errors': [{'message': 'Invalid parameters'}]},
            exceptions.DataValidationError,
            'Invalid parameters',
        ),
        (
            422,
            {'success': False, 'error': 'Amount exceeds limit'},
            exceptions.InvalidAmountError,
            'exceeds limit',
        ),
        (503, None, exceptions.ServiceUnavailableError, 'Unavailable'),
        (502, None, HTTPError, '502'),
    ],
)
def test_convert_preserves_http_errors(
    niquests_mock: niquests_mock.MockRouter,
    status: int,
    body: dict | None,
    exception: type[Exception],
    message: str,
) -> None:
    client = Client(api_key='test')
    route = niquests_mock.get('https://api.fairx.forex/v1/convert/USA/1/GBR')
    if body is None:
        route.respond(status_code=status, text='Upstream unavailable')
    else:
        route.respond(status_code=status, json=body)
    with pytest.raises(exception, match=message) as caught:
        client.convert.amount('USA', 'GBR', 1)
    if exception is not HTTPError:
        assert isinstance(caught.value.__cause__, HTTPError)


def test_stripe_namespace_matches_each_clients_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv('STRIPE_API_KEY', raising=False)
    preview = Client(api_key='test')
    configured = Client(api_key='test', stripe_api_key='sk_test')
    monkeypatch.setenv('STRIPE_API_KEY', 'sk_env')
    from_env = Client(api_key='test')
    remote_operations = {
        'create_checkout_session',
        'update_multicurrency_prices',
        'optim_publish_prices',
        'optim_apply_prices',
        'optim_create_checkout_session',
        'optim_create_product',
    }
    for client in (preview, configured, from_env):
        expected = {'optim_preview_prices'}
        if client is not preview:
            expected |= remote_operations
        assert {
            n for n in dir(client.stripe) if not n.startswith('_')
        } == expected
        assert {n for n in dir(client) if n.startswith('stripe_')} == {
            f'stripe_{name}' for name in expected
        }
        for name in expected:
            assert getattr(client, f'stripe_{name}') is getattr(
                client.stripe, name
            )
        assert client.stripe_optim_preview_prices([]) == []
    for name in remote_operations:
        assert not hasattr(preview.stripe, name)
        assert not hasattr(preview, f'stripe_{name}')


@pytest.mark.parametrize('namespace', ['convert', 'optim'])
def test_core_shortcuts_match_namespace(namespace: str) -> None:
    client = Client(api_key='test')
    group = getattr(client, namespace)
    operations = {name for name in dir(group) if not name.startswith('_')}
    assert operations
    assert {
        name for name in dir(client) if name.startswith(f'{namespace}_')
    } == {f'{namespace}_{name}' for name in operations}
    for name in operations:
        assert getattr(group, name) == getattr(client, f'{namespace}_{name}')


def test_stripe_transport_missing_keeps_only_local_preview() -> None:
    script = """import sys
import warnings
from fairx import Client

sys.modules['httpx'] = sys.modules['httpx2'] = None
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter('always')
    client = Client(api_key='test', stripe_api_key='sk_test')
assert any('HTTP transport' in str(item.message) for item in caught)
assert client.stripe.optim_preview_prices([]) == []
assert {n for n in dir(client) if n.startswith('stripe_')} == {
    'stripe_optim_preview_prices'
}
assert not hasattr(client.stripe, 'create_checkout_session')
"""
    subprocess.run([sys.executable, '-c', script], check=True)  # noqa: S603


def test_stripe_adapter_loaded_at_startup() -> None:
    script = """import sys
from fairx import Client

assert 'stripe.params.checkout' in sys.modules
"""
    subprocess.run([sys.executable, '-c', script], check=True)  # noqa: S603


@pytest.mark.parametrize('module', ['missing', 'incompatible'])
def test_unavailable_stripe_warns_only_for_configured_key(
    tmp_path: Path,
    module: str,
) -> None:
    if module == 'incompatible':
        (tmp_path / 'stripe.py').write_text('# No modern Stripe API\n')
    script = """import os
import sys
import warnings

if sys.argv[1] == 'missing':
    sys.modules['stripe'] = None

from fairx import Client

os.environ.pop('STRIPE_API_KEY', None)
with warnings.catch_warnings():
    warnings.simplefilter('error')
    Client(api_key='test')

for settings in ({'stripe_api_key': 'test'}, {}):
    if not settings:
        os.environ['STRIPE_API_KEY'] = 'test'
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        client = Client(api_key='test', **settings)
    assert len(caught) == 1, caught
    assert caught[0].category is RuntimeWarning
    assert 'fairx[stripe]' in str(caught[0].message)

assert not any(n == 'stripe' or n.startswith('stripe_') for n in dir(client))
assert not hasattr(client, 'stripe')
assert not callable(client.convert)
assert client.convert.amount == client.convert_amount
assert client.optim_get_recommendations_for_countries('unused', []) == {}
assert client.optim.get_recommendations_for_countries('unused', []) == {}
assert callable(client.optim.record_published_prices)
"""
    subprocess.run(  # noqa: S603
        [sys.executable, '-c', script, module],
        cwd=tmp_path,
        check=True,
    )
