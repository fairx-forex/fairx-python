"""Test the FairX API Client"""

# We test different methods of configuring the client (environment variables
# and directly passing the API key) as well as the validations on different
# input scenarios and API responses.

import pytest
import respx

from httpx import Response
from pydantic import ValidationError

from fairx import Client, exceptions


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
            self.client.convert('US', 'GB', -100.0)
        assert str(exc_info.value) == 'Amount must be positive'

    def test_convert_with_zero_amount(self) -> None:
        """Validate that zero amounts raise InvalidAmountError"""
        with pytest.raises(exceptions.InvalidAmountError) as exc_info:
            self.client.convert('US', 'GB', 0.0)
        assert str(exc_info.value) == 'Amount must be positive'

    def test_convert_with_valid_input(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that valid input returns a proper ConvertResponse"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={
                    'success': True,
                    'rawValue': '75.26',
                    'roundedValue': '75.00',
                    'formattedValue': '£75.00',
                },
                status_code=200,
            )
        )
        assert self.client.convert('US', 'GB', 100).formatted_value == '£75.00'

    def test_convert_with_missing_api_key(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that missing API key raises MissingApiKeyError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Missing API key'},
                status_code=401,
            )
        )
        with pytest.raises(exceptions.MissingApiKeyError):
            self.client.convert('US', 'GB', 100)

    def test_convert_with_invalid_api_key(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that invalid API key raises InvalidApiKeyError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Invalid API key'},
                status_code=401,
            )
        )
        with pytest.raises(exceptions.InvalidApiKeyError):
            self.client.convert('US', 'GB', 100)

    def test_convert_with_expired_api_key(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that expired API key raises ExpiredApiKeyError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Expired API key'},
                status_code=402,
            )
        )
        with pytest.raises(exceptions.ExpiredApiKeyError):
            self.client.convert('US', 'GB', 100)

    def test_convert_with_rate_limit_exceeded(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that rate limit exceeded raises RateLimitExceededError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Rate limit exceeded'},
                status_code=429,
            )
        )
        with pytest.raises(exceptions.RateLimitExceededError):
            self.client.convert('US', 'GB', 100)

    def test_convert_with_invalid_amount(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that invalid amount raises InvalidAmountError from API"""
        # Although the client-side validation should catch negative and zero
        # amounts, this test simulates a server-side validation error for
        # completeness, faking the response for a valid positive amount.
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Invalid amount'},
                status_code=422,
            )
        )
        with pytest.raises(exceptions.InvalidAmountError):
            # This is a server-side validation error, so we use a valid
            # positive amount to reach the API and trigger the error.
            self.client.convert('US', 'GB', 100)

    def test_convert_with_invalid_source_country(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that invalid source country raises InvalidSourceCountryError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/XX/100/GB',
        ).mock(
            return_value=Response(
                json={'error': 'Invalid source country'},
                status_code=422,
            )
        )
        with pytest.raises(exceptions.InvalidSourceCountryError):
            self.client.convert('XX', 'GB', 100)

    def test_convert_with_invalid_target_country(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Validate that invalid target country raises InvalidTargetCountryError"""
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/US/100/XX',
        ).mock(
            return_value=Response(
                json={'error': 'Invalid target country'},
                status_code=422,
            )
        )
        with pytest.raises(exceptions.InvalidTargetCountryError):
            self.client.convert('US', 'XX', 100)
