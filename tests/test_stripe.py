"""Unit Testing Stripe API Responses with mocked APIs"""

import pytest
import respx
import stripe

from httpx import Request, Response

from fairx import Client
from fairx.models import CountryAmount
from fairx.stripe import (
    CURRENCY_EXPONENTS,
    country_to_currency_code,
    format_amount_for_stripe,
    resolve_amounts,
    update_multicurrency_prices,
)


@pytest.fixture
def mock_fairx_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock FairX API responses for standard success scenarios"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/DEU').mock(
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

    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/CAN').mock(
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
def mock_fairx_api_eur_group(
    respx_mock: respx.MockRouter,
) -> respx.MockRouter:
    """Mock FairX API responses for EUR-zone countries"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/DEU').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '925.00',
                'roundedValue': '925.00',
                'formattedValue': '€925.00',
            },
            status_code=200,
        )
    )
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/FRA').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '918.00',
                'roundedValue': '918.00',
                'formattedValue': '€918.00',
            },
            status_code=200,
        )
    )
    return respx_mock


@pytest.fixture
def mock_stripe_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """Mock Stripe API responses for standard success scenarios"""
    respx_mock.post('https://api.stripe.com/v1/prices/price_test123').mock(
        return_value=Response(
            json={'id': 'price_test123', 'object': 'price'},
            status_code=200,
        )
    )
    return respx_mock


@pytest.fixture
def mock_fairx_api_same_currency(
    respx_mock: respx.MockRouter,
) -> respx.MockRouter:
    """Mock FairX API response for a same-currency collision (both USD)"""
    respx_mock.get('https://api.fairx.forex/api/v1/convert/USA/1000/ECU').mock(
        return_value=Response(
            json={
                'success': True,
                'rawValue': '740.00',
                'roundedValue': '740.00',
                'formattedValue': '$740.00',
            },
            status_code=200,
        )
    )
    return respx_mock


class TestCountryToCurrencyCode:
    """Tests for country_to_currency_code utility"""

    def test_valid_country_returns_lowercase_currency(self) -> None:
        """Validate that country code returns currency code in lowercase"""
        assert country_to_currency_code('USA') == 'usd'

    def test_valid_country_case_insensitive(self) -> None:
        """Validate that country code lookup is case-insensitive"""
        assert country_to_currency_code('deu') == 'eur'

    def test_unknown_country_raises_value_error(self) -> None:
        """Validate that unknown country code raises ValueError"""
        with pytest.raises(ValueError, match='Unknown country code'):
            country_to_currency_code('ZZZ')


class TestResolveAmounts:
    """Tests for resolve_amounts strategies"""

    def test_single_amount_returns_directly(self) -> None:
        """Validate that a single amount is returned directly"""
        amounts = [CountryAmount(country='DEU', amount=925.0)]
        assert resolve_amounts(amounts) == 925.0

    def test_highest_strategy(self) -> None:
        """Validate that 'highest' strategy returns the maximum amount"""
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
        ]
        assert resolve_amounts(amounts, 'highest') == 925.0

    def test_lowest_strategy(self) -> None:
        """Validate that 'lowest' strategy returns the minimum amount"""
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
        ]
        assert resolve_amounts(amounts, 'lowest') == 918.0

    def test_median_strategy(self) -> None:
        """Validate that 'median' strategy returns the median amount"""
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
            CountryAmount(country='LUX', amount=951.0),
        ]
        assert resolve_amounts(amounts, 'median') == 925.0

    def test_population_weighted_mean_strategy(self) -> None:
        """
        Test weighted mean strategy with countries that have population data

        Validate that 'population_weighted_mean' strategy returns the
        population-weighted mean correctly
        """
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
        ]
        result = resolve_amounts(amounts, 'population_weighted_mean')
        # DEU pop ~84M, FRA pop ~65M — result should be closer to DEU
        assert 918.0 < result < 925.0

    def test_population_weighted_mean_falls_back_to_median(
        self,
    ) -> None:
        """
        Test weighted mean strategy with countries that have no population data

        Validate that 'population_weighted_mean' falls back to median if
        population data is missing
        """
        amounts = [
            CountryAmount(country='ZZ1', amount=100.0),
            CountryAmount(country='ZZ2', amount=200.0),
            CountryAmount(country='ZZ3', amount=300.0),
        ]
        result = resolve_amounts(amounts, 'population_weighted_mean')
        assert result == 200.0  # median fallback

    def test_invalid_strategy_raise_value_error(self) -> None:
        """Validate that an invalid strategy raises ValueError"""
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
        ]

        with pytest.raises(
            ValueError, match='Unknown strategy: invalid_strategy'
        ):
            resolve_amounts(amounts, strategy='invalid_strategy')


class TestStripeInputValidation:
    """Test for input validation that happens before any API calls"""

    def test_update_without_stripe_api_key(self) -> None:
        """Test that missing Stripe API key raises ValueError"""
        client_without_stripe = Client(api_key='test_fairx_key')

        with pytest.raises(
            ValueError, match='Stripe API key is not configured'
        ):
            update_multicurrency_prices(
                client=client_without_stripe,
                price_id='price_test123',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
            )


class TestFormatAmountForStripe:
    """Tests for format_amount_for_stripe conversion"""

    def test_standard_currency_multiplies_by_100(self) -> None:
        """Validate that standard currencies are multiplied by 100 and round"""
        assert format_amount_for_stripe(1361.53, 'cad') == 136153

    def test_standard_currency_rounds_half_up(self) -> None:
        """Validate that standard currencies round half up"""
        assert format_amount_for_stripe(8.505, 'usd') == 851

    def test_zero_decimal_currency_no_multiplier(self) -> None:
        """Validate that zero-decimal currencies are not multiplied"""
        assert format_amount_for_stripe(500.4, 'jpy') == 500

    def test_zero_decimal_currency_rounds(self) -> None:
        """Validate that zero-decimal currencies round correctly"""
        assert format_amount_for_stripe(500.6, 'jpy') == 501

    def test_all_zero_decimal_currencies_recognised(self) -> None:
        """Validate that all zero-decimal currencies are recognised"""
        for cur, exp in CURRENCY_EXPONENTS.items():
            if exp == 0:
                assert format_amount_for_stripe(100.0, cur) == 100

    def test_three_decimal_currency_multiplies_by_1000(self) -> None:
        """Validate that three-decimal currencies are multiplied by 1000"""
        assert format_amount_for_stripe(3.500, 'kwd') == 3500

    def test_sub_unit_value_not_truncated_to_zero(self) -> None:
        """Validate that small sub-unit values are not truncated to zero"""
        # The original bug: int(0.87) * 100 == 0
        assert format_amount_for_stripe(0.87, 'usd') == 87


class TestStripeSuccessScenarios:
    """Unit tests for successful Stripe operations with mocked APIs"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
        )

    def test_update_single_country_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update a single target country"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU'},
        )

    def test_update_multiple_country_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update multiple target countries"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'CAN'},
        )

    def test_update_empty_target_countries_workflow(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Successfully update Stripe price with no target countries"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries=set(),
        )

    def test_update_currency_conversion(
        self,
        mock_fairx_api: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Verify FairX results are correctly transformed for Stripe"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU'},
        )

        request_data = captured_requests[0].content.decode()
        assert 'currency_options[eur][unit_amount]=85000' in request_data
        assert 'currency_options[usd][unit_amount]=100000' in request_data

    def test_overlapping_currency_resolves_to_single_entry(
        self,
        mock_fairx_api_eur_group: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """DEU and FRA both resolve to EUR — one eur entry expected"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'FRA'},
            currency_resolution_strategy='highest',
        )

        request_data = captured_requests[0].content.decode()
        # highest of 925 and 918 is 925 → 925.0 converted to 92500 in Stripe ¢
        assert 'currency_options[eur][unit_amount]=92500' in request_data
        assert 'currency_options[usd][unit_amount]=100000' in request_data

    def test_population_weighted_mean_strategy(
        self,
        mock_fairx_api_eur_group: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """population_weighted_mean collapses EUR countries by pop"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'FRA'},
            currency_resolution_strategy='population_weighted_mean',
        )

        request_data = captured_requests[0].content.decode()
        # Weighted mean of 925@84M and 918@65M ≈ 921.96
        # round(921.96 * 100) = 92196
        assert 'currency_options[eur][unit_amount]=92196' in request_data


class TestSameCurrencyPolicy:
    """Tests for same-currency collision handling"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
        )

    def test_preserve_source_skips_same_currency_target(
        self,
        mock_fairx_api_same_currency: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """preserve_source: ECU shares USD with USA"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='preserve_source',
        )

        request_data = captured_requests[0].content.decode()
        # ECU is skipped — USD slot stays at the original 1000 cents
        assert 'currency_options[usd][unit_amount]=1000' in request_data

    def test_reprice_source_target_only_reprices_from_target_countries(
        self,
        mock_fairx_api_same_currency: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """reprice_source_target_only: ECU's FairX rate replaces USD slot"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='reprice_source_target_only',
        )

        request_data = captured_requests[0].content.decode()
        # ECU FairX result (740.00) → 740 * 100 = 74000 cents
        assert 'currency_options[usd][unit_amount]=74000' in request_data

    def test_reprice_source_include_source_seeds_pool_with_original_amount(
        self,
        mock_fairx_api_same_currency: respx.MockRouter,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """reprice_source_include_source: source amount included in solve"""
        captured_requests: list[Request] = []

        def capture_request(request: Request) -> Response:
            captured_requests.append(request)
            return Response(
                json={'id': 'price_test123', 'object': 'price'},
                status_code=200,
            )

        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(side_effect=capture_request)

        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='reprice_source_include_source',
            currency_resolution_strategy='highest',
        )

        request_data = captured_requests[0].content.decode()
        # Pool = [USA: 1000, ECU: 740] — highest = 1000 → 100000 cents
        assert 'currency_options[usd][unit_amount]=100000' in request_data


class TestStripeErrorHandling:
    """Tests for Stripe API error response scenarios"""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests"""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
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
                        'param': 'price_id',
                    }
                },
                status_code=400,
            )
        )

        with pytest.raises(stripe.error.InvalidRequestError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test456',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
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
                        'param': 'unit_amount',
                    }
                },
                status_code=400,
            )
        )

        with pytest.raises(stripe.error.InvalidRequestError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount='1000',
                source_country='USA',
                target_countries=set(),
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
                        'message': 'Invalid API Key provided',
                    }
                },
                status_code=401,
            )
        )

        with pytest.raises(stripe.error.AuthenticationError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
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
                        'message': 'Too many requests made too quickly',
                    }
                },
                status_code=429,
            )
        )

        with pytest.raises(stripe.error.RateLimitError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
            )

    def test_permission_error(
        self,
        mock_stripe_api: respx.MockRouter,
    ) -> None:
        """Test error propagation when Stripe returns permission error"""
        mock_stripe_api.post(
            'https://api.stripe.com/v1/prices/price_test123'
        ).mock(
            return_value=Response(
                json={
                    'error': {
                        'type': 'permission_error',
                        'message': 'You do not have permission',
                    }
                },
                status_code=403,
            )
        )

        with pytest.raises(stripe.error.PermissionError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
            )
