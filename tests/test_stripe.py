"""Unit Testing Stripe API Responses without Real API Calls"""

import pytest
import respx
import stripe

from httpx import Request, Response

from fairx import Client
from fairx.stripe import update_multicurrency_prices


@pytest.fixture
def mock_fairx_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock FairX API responses for standard success scenarios"""
    # Mock FairX API responses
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


class TestStripeIntegration:
    """Unit tests for Stripe API response handling"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key'
        )

#WIP: Task List for unit testing Stripe responses
# 1. Success scenarios - verify integration workflow completes
#    - 1a. Single currency conversion
#    - 1b. Multiple currency conversions
#    - 1c. Empty target currencies (source only)
# 2. Data transformation - verify FairX data -> Stripe format
#    - 2a. Currency amount conversion to cents (8.50 -> 850)
# 3. Stripe error responses - verify error handling
#    - 3a. Invalid price_id (404 from Stripe)
#    - 3b. Authentication error (401 from Stripe) 
#    - 3c. Rate limiting (429 from Stripe)
#    - 3d. Invalid request format (400 from Stripe)

    # 1a.
    def test_covert_single_currency_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully covert a single currency and update Stripe price"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies={'EUR'},
        )
        assert self.client.convert(
            'USD', 'EUR', 1000).formatted_value == '€850.00'

    # 1b.
    def test_convert_multiple_currency_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully convert multiple currencies and update Stripe prices"""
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

    # 1c.
    def test_empty_target_currencies_workflow(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update Stripe price with no currency conversions (source only)"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies=set(),  # No FairX calls should be made
        )
        assert self.client.convert(
            'USD', 'USD', 1000).formatted_value == '$1000.00'

    # 2.
    def test_currency_conversion(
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
    
    #WIP: Implement tests
    def test_invalid_price_id(self)

    def test_authentication_error(self)

    def test_rate_limiting(self)

    def test_invalid_request_format(self)










# Note: Existing code
    # def test_currency_conversion_math(
    #     self,
    #     respx_mock: respx.MockRouter,
    # ) -> None:
    #     """Test that currency amounts are correctly converted for Stripe"""
    #     # Mock FairX conversion API to return specific rate
    #     respx_mock.get(
    #         f'{self.client.settings.fairx_url}api/v1/convert/USD/1000/EUR',
    #     ).mock(
    #         return_value=Response(
    #             json={
    #                 'success': True,
    #                 'rawValue': '8.50',
    #                 'roundedValue': '8.50',
    #                 'formattedValue': '€8.50',
    #             },
    #             status_code=200,
    #         )
    #     )

    #     # Capture what data gets sent to Stripe
    #     captured_requests: list[Request] = []
    #     def capture_request(request: Request) -> Response:
    #         captured_requests.append(request)
    #         return Response(
    #             json={'id': 'price_test123', 'object': 'price'},
    #             status_code=200
    #         )

    #     respx_mock.post(
    #         'https://api.stripe.com/v1/prices/price_test123'
    #     ).mock(side_effect=capture_request)

    #     # Execute the function
    #     update_multicurrency_prices(
    #         client=self.client,
    #         price_id='price_test123',
    #         new_amount=1000,  # $10.00 in cents
    #         source_currency='USD',
    #         target_currencies={'EUR'},
    #     )

    #     # Verify our conversion math
    #     assert len(captured_requests) == 1
    #     request_data = captured_requests[0].content.decode()
    #     assert 'unit_amount=1000' in request_data  # Source amount unchanged
    #     assert 'unit_amount=850' in request_data   # 8.50 * 100 = 850

    # def test_successful_single_currency_workflow(
    #     self,
    #     mock_apis,
    # ) -> None:
    #     """Test complete FairX to Stripe workflow with single currency"""
    #     # Execute and verify no exceptions (APIs already mocked)
    #     update_multicurrency_prices(
    #         client=self.client,
    #         price_id='price_test123',
    #         new_amount=1000,
    #         source_currency='USD',
    #         target_currencies={'EUR'},
    #     )

    # def test_successful_multiple_currency_workflow(
    #     self,
    #     mock_apis,
    # ) -> None:
    #     """Test complete workflow with multiple target currencies"""
    #     # Override with additional GBP conversion mock
    #     mock_apis.get(
    #         "https://api.fairx.com/api/v1/convert/USD/1000/GBP"
    #     ).mock(
    #         return_value=Response(
    #             json={
    #                 'success': True,
    #                 'rawValue': '750.00',
    #                 'roundedValue': '750.00',
    #                 'formattedValue': '£750.00',
    #             },
    #             status_code=200,
    #         )
    #     )

    #     # Execute and verify no exceptions with multiple currencies
    #     update_multicurrency_prices(
    #         client=self.client,
    #         price_id='price_test123',
    #         new_amount=1000,
    #         source_currency='USD',
    #         target_currencies={'EUR', 'GBP'},
    #     )

    # def test_empty_target_currencies_workflow(
    #     self,
    #     mock_apis,
    # ) -> None:
    #     """Test workflow with no currency conversions (source only)"""
    #     # Execute with empty target currencies (only Stripe mock needed)
    #     update_multicurrency_prices(
    #         client=self.client,
    #         price_id='price_test123',
    #         new_amount=1000,
    #         source_currency='USD',
    #         target_currencies=set(),  # No FairX calls should be made
    #     )

    # def test_stripe_authentication_error(
    #     self,
    #     mock_apis,
    # ) -> None:
    #     """Test how our code handles Stripe authentication errors"""
    #     # Override Stripe mock to return authentication error
    #     mock_apis.post(
    #         'https://api.stripe.com/v1/prices/price_test123'
    #     ).mock(
    #         return_value=Response(
    #             json={
    #                 'error': {
    #                     'type': 'authentication_error',
    #                     'message': 'Invalid API Key provided: sk_test_****',
    #                 }
    #             },
    #             status_code=401,
    #         )
    #     )

    #     # Verify our code properly propagates Stripe auth errors
    #     with pytest.raises(Exception, match=r"Invalid API Key|authentication"):
    #         update_multicurrency_prices(
    #             client=self.client,
    #             price_id='price_test123',
    #             new_amount=1000,
    #             source_currency='USD',
    #             target_currencies={'EUR'},  # FairX call mocked by fixture
    #         )


