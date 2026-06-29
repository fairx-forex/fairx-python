"""Unit Testing Stripe API Responses with mocked APIs"""

import pytest
import respx
import stripe

from fairx import Client
from fairx.models import CountryAmount
from fairx.stripe import (
    CURRENCY_EXPONENTS,
    country_to_currency_code,
    format_amount_for_stripe,
    resolve_amounts,
    update_multicurrency_prices,
)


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
        capture_stripe_modify_calls: list[dict[str, object]],
        stripe_mock_base_url: str,
    ) -> None:
        """Successfully update a single target country"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU'},
        )

        assert stripe.api_base == stripe_mock_base_url
        assert capture_stripe_modify_calls[0]['price_id'] == 'price_test123'

    def test_update_multiple_country_workflow(
        self,
        mock_fairx_api: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """Successfully update multiple target countries"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'CAN'},
        )

        assert capture_stripe_modify_calls[0]['price_id'] == 'price_test123'

    def test_update_empty_target_countries_workflow(
        self,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """Successfully update Stripe price with no target countries"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries=set(),
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['usd']['unit_amount'] == 100000

    def test_update_currency_conversion(
        self,
        mock_fairx_api: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """Verify FairX results are correctly transformed for Stripe"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU'},
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['eur']['unit_amount'] == 85000
        assert payload['usd']['unit_amount'] == 100000

    def test_overlapping_currency_resolves_to_single_entry(
        self,
        mock_fairx_api_eur_group: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """DEU and FRA both resolve to EUR — one eur entry expected"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'FRA'},
            currency_resolution_strategy='highest',
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['eur']['unit_amount'] == 92500
        assert payload['usd']['unit_amount'] == 100000

    def test_population_weighted_mean_strategy(
        self,
        mock_fairx_api_eur_group: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """population_weighted_mean collapses EUR countries by pop"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU', 'FRA'},
            currency_resolution_strategy='population_weighted_mean',
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['eur']['unit_amount'] == 92196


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
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """preserve_source: ECU shares USD with USA"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='preserve_source',
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['usd']['unit_amount'] == 100000

    def test_reprice_source_target_only_reprices_from_target_countries(
        self,
        mock_fairx_api_same_currency: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """reprice_source_target_only: ECU's FairX rate replaces USD slot"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='reprice_source_target_only',
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['usd']['unit_amount'] == 74000

    def test_reprice_source_include_source_seeds_pool_with_original_amount(
        self,
        mock_fairx_api_same_currency: respx.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """reprice_source_include_source: source amount included in solve"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'ECU'},
            same_currency_policy='reprice_source_include_source',
            currency_resolution_strategy='highest',
        )

        payload = capture_stripe_modify_calls[0]['currency_options']
        assert payload['usd']['unit_amount'] == 100000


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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test handling of invalid price_id"""

        def raise_invalid_request_error(*_: object, **__: object) -> None:
            msg = 'No such price: price_test456'
            raise stripe.error.InvalidRequestError(
                msg,
                'price_id',
            )

        monkeypatch.setattr(stripe.Price, 'modify', raise_invalid_request_error)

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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test handling of invalid unit amount type"""

        def raise_invalid_request_error(*_: object, **__: object) -> None:
            msg = 'Invalid unit_amount: must be an integer'
            raise stripe.error.InvalidRequestError(
                msg,
                'unit_amount',
            )

        monkeypatch.setattr(stripe.Price, 'modify', raise_invalid_request_error)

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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test handling of authentication errors from Stripe"""

        def raise_auth_error(*_: object, **__: object) -> None:
            raise stripe.error.AuthenticationError

        monkeypatch.setattr(stripe.Price, 'modify', raise_auth_error)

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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test error propagation when Stripe rate limits requests"""

        def raise_rate_limit_error(*_: object, **__: object) -> None:
            raise stripe.error.RateLimitError

        monkeypatch.setattr(stripe.Price, 'modify', raise_rate_limit_error)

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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test error propagation when Stripe returns permission error"""

        def raise_permission_error(*_: object, **__: object) -> None:
            raise stripe.error.PermissionError

        monkeypatch.setattr(stripe.Price, 'modify', raise_permission_error)

        with pytest.raises(stripe.error.PermissionError):
            update_multicurrency_prices(
                client=self.client,
                price_id='price_test123',
                new_amount=1000,
                source_country='USA',
                target_countries=set(),
            )
