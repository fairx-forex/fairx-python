"""Test the FairX API Client"""

# We test different methods of configuring the client (environment variables
# and directly passing the API key) as well as the validations on different
# input scenarios and API responses.

import pytest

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
