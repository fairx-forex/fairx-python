"""Unit Testing Stripe API Responses with mocked API responses"""

import pytest
import respx
import stripe

from httpx import Request, Response

from fairx import Client
from fairx.stripe import update_multicurrency_prices


@pytest.fixture
def mock_fairx_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock FairX API responses for standard success scenarios"""
    respx_mock.get(
        "https://api.fairx.com/api/v1/convert/USD/1000/EUR"
    ).mock(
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

    respx_mock.get(
        "https://api.fairx.com/api/v1/convert/USD/1000/CAD"
    ).mock(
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
def mock_stripe_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock Stripe API responses for standard success scenarios"""
    respx_mock.post(
        'https://api.stripe.com/v1/prices/price_test123'
    ).mock(
        return_value=Response(
            json={'id': 'price_test123', 'object': 'price'},
            status_code=200,
        )
    )
    return respx_mock

class TestStripeSuccessScenarios:
    """Unit tests for successful Stripe operations with mocked APIs"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key'
        )

    def test_update_single_currency_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update a single currency and update Stripe price"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies={'EUR'},
        )
        assert self.client.convert(
            'USD', 'EUR', 1000).formatted_value == '€850.00'

    def test_update_multiple_currency_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update multiple currencies and update Stripe prices"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies={'EUR', 'CAD'},
        )
        assert self.client.convert(
            'USD', 'EUR', 1000).formatted_value == '€850.00'
        assert self.client.convert(
            'USD', 'CAD', 1000).formatted_value == 'CA$1361.53'

    def test_update_empty_target_currencies_workflow(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update Stripe price with no currency conversions"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies=set(),  # No FairX calls should be made
        )
        assert self.client.convert(
            'USD', 'USD', 1000).formatted_value == '$1000.00'

    def test_update_currency_conversion(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Verify FairX results are correctly transformed for Stripe"""
        # Capture what gets sent to Stripe
        captured_requests: list[Request] = []
        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200
             )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,  # $10.00 in cents
            source_currency='USD',
            target_currencies={'EUR'},
        )

        # Verify the conversion
        request_data = captured_requests[0].content.decode()
        assert 'unit_amount=85000' in request_data


class TestStripeErrorHandling:
    """Tests for Stripe API error response scenarios"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key'
        )

    def test_update_with_invalid_price_id(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test handling of invalid price_id"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test456'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'invalid_request_error',
                        'code': 'resource_missing',
                        'message': 'No such price: price_test456',
                        'param': 'price_id'}
                    },
                status_code=400
            )
        )

        with pytest.raises(stripe.error.InvalidRequestError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test456',
                new_amount=1000,
                source_currency='USD',
                target_currencies={'EUR'},
            )

    def test_update_with_invalid_unit_amount_type(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test handling of invalid unit amount type"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'invalid_request_error',
                        'code': 'parameter_invalid_integer',
                        'message': 'Invalid unit_amount: must be an integer',
                        'param': 'unit_amount'
                    }
                },
                status_code=400
            )
        )

        with pytest.raises(stripe.error.InvalidRequestError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount='1000',
                source_currency='USD',
                target_currencies={'EUR'},
            )

    def test_update_with_invalid_currency_code_format(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test handling of invalid currency code format"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'invalid_request_error',
                        'message': 'Invalid currency code',
                        'param': 'currency'
                        }
                    },
                    status_code=400
            )
        )

        with pytest.raises(stripe.error.InvalidRequestError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_currency='US',  # Invalid currency code
                target_currencies={'EUR'},
            )

    def test_authentication_error(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test handling of authentication errors from Stripe"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'authentication_error',
                        'message': 'Invalid API Key provided'
                        }
                    },
                status_code=401
            )
        )

        with pytest.raises(stripe.error.AuthenticationError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_currency='USD',
                target_currencies={'EUR'},
            )

    def test_rate_limit_error(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test error propagation when Stripe rate limits requests"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'rate_limit_error',
                        'code': 'rate_limit',
                        'message': 'Too many requests made too quickly'
                        }
                    },
                status_code=429
            )
        )

        with pytest.raises(stripe.error.RateLimitError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_currency='USD',
                target_currencies={'EUR'},
            )

    def test_permission_error(
            self,
            mock_stripe_api: respx.MockRouter,
        ) -> None:
            """Test error propagation when Stripe returns a permission error"""
            mock_stripe_api.post(
                'https://api.stripe.com/v1/prices/price_test123'
            ).mock(
                return_value=Response(
                    json={
                        'error': {
                            'type': 'permission_error',
                            'message': 'You do not have permission'
                            }
                        },
                    status_code=403
                )
            )

            with pytest.raises(stripe.error.PermissionError):
                update_multicurrency_prices(
                    client=self.client,
                    price_id='price_test123',
                    new_amount=1000,
                    source_currency='USD',
                    target_currencies={'EUR'},
                )
