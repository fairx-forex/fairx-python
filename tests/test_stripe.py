"""Unit Testing Stripe API Responses without Real API Calls"""

import pytest
import respx
import stripe

from httpx import Request, Response

from fairx import Client
from fairx.stripe import update_multicurrency_prices

# WIP: Create a fixture to set up the general purpose mocks
@pytest.fixture
def mock_fairx_api(respx_mock: respx.MockRouter) -> None:
    """Mock FairX API responses to isolate Stripe unit testing"""
    respx_mock.get(
        "https://api.fairx.com/api/v1/convert/USD/1000/EUR"
    ).mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '842.94',
                'roundedValue': '842.94',
                'formattedValue': '€842.94',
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



class TestStripeIntegration:
    """Tests related to Stripe integration"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key'
        )

    def test_stripe_api_key_configuration(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Test that our code properly sets Stripe API key from client"""
        # Mock Stripe API response
        respx_mock.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )
        )

        # Execute the function
        # MOVE THIS PATTERNS TO THE GENERAL-PURPOSE MOCK FIXTURE
        # right now, this calls our api; set up a mock
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies=set(),  # No conversions needed
        )

        # Verify the Stripe API key
        assert stripe.api_key == 'sk_test_stripe_key'

    def test_currency_conversion_math(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Test that currency amounts are correctly converted for Stripe"""
        # Mock FairX conversion API to return specific rate
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/USD/1000/EUR',
        ).mock(
            return_value=Response(
                json={
                    'success': True,
                    'rawValue': '8.50',
                    'roundedValue': '8.50',
                    'formattedValue': '€8.50',
                },
                status_code=200,
            )
        )

        # Capture what data gets sent to Stripe
        captured_requests: list[Request] = []
        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200
            )

        respx_mock.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        # Execute the function
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,  # $10.00 in cents
            source_currency='USD',
            target_currencies={'EUR'},
        )

        # Verify our conversion math
        assert len(captured_requests) == 1
        request_data = captured_requests[0].content.decode()
        assert 'unit_amount=1000' in request_data  # Source amount unchanged
        assert 'unit_amount=850' in request_data   # 8.50 * 100 = 850

    def test_successful_single_currency_workflow(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Test complete FairX to Stripe workflow with single currency"""
        # Mock FairX conversion API
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/USD/1000/EUR',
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

        # Mock Stripe price update API
        respx_mock.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'id': 'price_test123',
                    'object': 'price',
                    'currency_options': {
                        'USD': {'unit_amount': 1000},
                        'EUR': {'unit_amount': 85000},
                    },
                },
                status_code=200,
            )
        )

        # Execute and verify no exceptions ->
        # MOVE THIS PATTERNS TO THE GENERAL-PURPOSE MOCK FIXTURE
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies={'EUR'},
        )

    def test_successful_multiple_currency_workflow(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Test complete workflow with multiple target currencies"""
        # Mock FairX conversion for EUR
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/USD/1000/EUR',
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

        # Mock FairX conversion for GBP
        respx_mock.get(
            f'{self.client.settings.fairx_url}api/v1/convert/USD/1000/GBP',
        ).mock(
            return_value=Response(
                json={
                    'success': True,
                    'rawValue': '750.00',
                    'roundedValue': '750.00',
                    'formattedValue': '£750.00',
                },
                status_code=200,
            )
        )

        # Mock Stripe price update
        respx_mock.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'id': 'price_test123',
                    'object': 'price',
                    'currency_options': {
                        'USD': {'unit_amount': 1000},
                        'EUR': {'unit_amount': 85000},
                        'GBP': {'unit_amount': 75000},
                    },
                },
                status_code=200,
            )
        )

        # Execute and verify no exceptions with multiple currencies
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies={'EUR', 'GBP'},
        )

# ADD: check if FairX is being called when it should not be
    def test_empty_target_currencies_workflow(
        self,
        respx_mock: respx.MockRouter,
    ) -> None:
        """Test workflow with no currency conversions (source only)"""
        # Mock Stripe API for source currency only update
        respx_mock.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'id': 'price_test123',
                    'object': 'price',
                    'currency_options': {
                        'USD': {'unit_amount': 1000},
                    },
                },
                status_code=200,
            )
        )

        # Execute with empty target currencies
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_currency='USD',
            target_currencies=set(),
        )


