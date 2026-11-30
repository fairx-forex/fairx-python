"""Unit Testing Stripe API Responses with mocked APIs"""

import niquests_mock
import pytest
import stripe

from fairx import Client, exceptions as fairx_exceptions
from fairx.models import CountryAmount
from fairx.stripe import (
    CURRENCY_EXPONENTS,
    create_checkout_session,
    format_amount_for_stripe,
    resolve_amounts,
    update_multicurrency_prices,
)

pytest_plugins = [
    'tests.fairx_test_fixtures',
    'tests.stripe_test_fixtures',
]


class TestResolveAmounts:
    """Tests for resolve_amounts strategies"""

    def test_empty_amounts_raise_value_error(self) -> None:
        """Validate that empty amounts list raises ValueError"""
        with pytest.raises(ValueError, match='No amounts provided'):
            resolve_amounts([])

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

    def test_median_strategy_even_number_of_amounts(self) -> None:
        """Validate that 'median' strategy returns the average of two middle amounts for even number of amounts"""
        amounts = [
            CountryAmount(country='A', amount=10.0),
            CountryAmount(country='B', amount=40.0),
            CountryAmount(country='C', amount=20.0),
            CountryAmount(country='D', amount=30.0),
        ]
        assert resolve_amounts(amounts, 'median') == (20.0 + 30.0) / 2

    def test_population_weighted_mean_strategy(self) -> None:
        """
        Test weighted mean strategy with countries that have population data.

        Qualitative check:
        - result stays between the two input amounts
        - result is closer to the amount for the higher-population country
        """
        amounts = [
            CountryAmount(country='DEU', amount=925.0),
            CountryAmount(country='FRA', amount=918.0),
        ]
        result = resolve_amounts(amounts, 'population_weighted_mean')

        # Bounded between lower and upper input amounts
        assert 918.0 < result < 925.0

        # Closer to DEU amount than FRA amount due to higher population
        assert abs(result - 925.0) < abs(result - 918.0)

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

        with pytest.raises(fairx_exceptions.StripeMissingApiKeyError):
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
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_modify_calls: list[dict[str, object]],
    ) -> None:
        """Successfully update a single target country"""
        update_multicurrency_prices(
            client=self.client,
            price_id='price_test123',
            new_amount=1000,
            source_country='USA',
            target_countries={'DEU'},
        )

        assert capture_stripe_modify_calls[0]['price_id'] == 'price_test123'

    def test_update_multiple_country_workflow(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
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
        mock_fairx_api: niquests_mock.MockRouter,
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
        assert payload['eur']['unit_amount'] == 92500
        assert payload['usd']['unit_amount'] == 100000

    def test_overlapping_currency_resolves_to_single_entry(
        self,
        mock_fairx_api_eur_group: niquests_mock.MockRouter,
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
        mock_fairx_api_eur_group: niquests_mock.MockRouter,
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
        mock_fairx_api_same_currency: niquests_mock.MockRouter,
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
        mock_fairx_api_same_currency: niquests_mock.MockRouter,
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
        mock_fairx_api_same_currency: niquests_mock.MockRouter,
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

        monkeypatch.setattr(
            stripe.Price, 'modify', raise_invalid_request_error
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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test handling of invalid unit amount type"""

        def raise_invalid_request_error(*_: object, **__: object) -> None:
            msg = 'Invalid unit_amount: must be an integer'
            raise stripe.error.InvalidRequestError(
                msg,
                'unit_amount',
            )

        monkeypatch.setattr(
            stripe.Price, 'modify', raise_invalid_request_error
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


class TestCheckoutInputValidation:
    """Tests for checkout-specific input validation."""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests."""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
        )

    def test_create_checkout_without_stripe_api_key(self) -> None:
        """Missing Stripe API key should fail before API calls."""
        client_without_stripe = Client(api_key='test_fairx_key')

        with pytest.raises(fairx_exceptions.StripeMissingApiKeyError):
            create_checkout_session(
                client=client_without_stripe,
                source_country='USA',
                transaction_country='DEU',
                line_items=[
                    {
                        'price_data': {
                            'unit_amount': 1000,
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_missing_line_items_raises_error(self) -> None:
        """line_items is required for FairX checkout creation."""
        with pytest.raises(fairx_exceptions.StripeLineItemsMissingError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_existing_price_is_rejected(self) -> None:
        """Existing Stripe Price objects cannot be adjusted by FairX."""
        with pytest.raises(fairx_exceptions.StripePriceTypeIncludedError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[{'price': 'price_123', 'quantity': 1}],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_missing_price_data_is_rejected(self) -> None:
        """Each line item must provide price_data."""
        with pytest.raises(fairx_exceptions.StripePriceDataMissingError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[{'quantity': 1}],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_preseeded_currency_is_rejected(self) -> None:
        """FairX owns the transaction currency for checkout."""
        with pytest.raises(fairx_exceptions.StripeCurrencyIncludedError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[
                    {
                        'price_data': {
                            'currency': 'usd',
                            'unit_amount': 1000,
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_unit_amount_decimal_is_rejected(self) -> None:
        """Decimal unit amounts are not accepted in the FairX wrapper."""
        with pytest.raises(
            fairx_exceptions.StripeUnitAmountDecimalIncludedError
        ):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[
                    {
                        'price_data': {
                            'unit_amount': 1000,
                            'unit_amount_decimal': '1000',
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_missing_unit_amount_is_rejected(self) -> None:
        """unit_amount is required in inline price_data."""
        with pytest.raises(fairx_exceptions.StripeUnitAmountMissingError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[
                    {
                        'price_data': {
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )

    def test_same_source_and_transaction_country_is_rejected(self) -> None:
        """Checkout requires different source and transaction countries."""
        with pytest.raises(fairx_exceptions.StripeSameCountryError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country=' usa ',
                line_items=[
                    {
                        'price_data': {
                            'unit_amount': 1000,
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )


class TestCheckoutSuccessScenarios:
    """Unit tests for successful Stripe checkout creation."""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests."""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
        )

    def test_checkout_converts_inline_price_data(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        """Checkout payload should be rewritten with FairX currency data."""
        result = create_checkout_session(
            client=self.client,
            source_country='USA',
            transaction_country='DEU',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 1000,
                        'product_data': {'name': 'Test product'},
                    },
                    'quantity': 1,
                }
            ],
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        line_item = payload['line_items'][0]
        assert line_item['price_data']['currency'] == 'eur'
        assert line_item['price_data']['unit_amount'] == 925
        assert result['id'] == 'cs_test_123'

    def test_checkout_converts_each_line_item(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        """Each inline price should be converted independently."""
        create_checkout_session(
            client=self.client,
            source_country='USA',
            transaction_country='CAN',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 1000,
                        'product_data': {'name': 'First product'},
                    },
                    'quantity': 1,
                },
                {
                    'price_data': {
                        'unit_amount': 2000,
                        'product_data': {'name': 'Second product'},
                    },
                    'quantity': 3,
                },
            ],
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        line_items = payload['line_items']
        assert line_items[0]['price_data']['currency'] == 'cad'
        assert line_items[0]['price_data']['unit_amount'] == 1362
        assert line_items[1]['price_data']['currency'] == 'cad'
        assert line_items[1]['price_data']['unit_amount'] == 2723

    @pytest.mark.parametrize('enabled', [True, False])
    def test_checkout_consumes_metadata_option(
        self,
        *,
        enabled: bool,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        metadata = {'order_id': 'ord_123'}
        self.client.stripe_create_checkout_session(
            add_metadata=enabled,
            source_country='USA',
            transaction_country='DEU',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 1000,
                        'product_data': {'name': 'Test product'},
                    },
                    'quantity': 1,
                }
            ],
            metadata=metadata,
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        expected = dict(metadata)
        if enabled:
            expected.update(
                fairx_source_country='USA', fairx_transaction_country='DEU'
            )
        assert 'add_metadata' not in payload
        assert payload['metadata'] == expected
        assert metadata == {'order_id': 'ord_123'}

    def test_checkout_preserves_zero_decimal_currency_units(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        """JPY and KRW amounts remain in their zero-decimal units."""
        create_checkout_session(
            client=self.client,
            source_country='JPN',
            transaction_country='KOR',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 1000,
                        'product_data': {'name': 'Test product'},
                    },
                    'quantity': 1,
                }
            ],
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        line_item = payload['line_items'][0]

        assert line_item['price_data']['currency'] == 'krw'
        assert line_item['price_data']['unit_amount'] == 9000

    def test_checkout_handles_isk_amount_exception(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        """Stripe's ISK representation converts to FairX major units."""
        create_checkout_session(
            client=self.client,
            source_country='ISL',
            transaction_country='USA',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 500,
                        'product_data': {'name': 'Test product'},
                    },
                    'quantity': 1,
                }
            ],
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        line_item = payload['line_items'][0]

        assert line_item['price_data']['currency'] == 'usd'
        assert line_item['price_data']['unit_amount'] == 400

    def test_checkout_handles_ugx_amount_exception(
        self,
        mock_fairx_api: niquests_mock.MockRouter,
        capture_stripe_checkout_create_calls: list[dict[str, object]],
    ) -> None:
        """Stripe's UGX representation converts to FairX major units."""
        create_checkout_session(
            client=self.client,
            source_country='UGA',
            transaction_country='USA',
            line_items=[
                {
                    'price_data': {
                        'unit_amount': 500,
                        'product_data': {'name': 'Test product'},
                    },
                    'quantity': 1,
                }
            ],
            mode='payment',
            success_url='https://example.com/success',
            cancel_url='https://example.com/cancel',
        )

        payload = capture_stripe_checkout_create_calls[0]
        line_item = payload['line_items'][0]

        assert line_item['price_data']['currency'] == 'usd'
        assert line_item['price_data']['unit_amount'] == 400


class TestCheckoutStripeErrorHandling:
    """Tests for Stripe checkout API error propagation."""

    client: Client

    @pytest.fixture(autouse=True)
    def setup_client(self) -> None:
        """Create a client instance for tests."""
        self.client = Client(
            api_key='test_fairx_key',
            stripe_api_key='sk_test_stripe_key',
        )

    def test_checkout_permission_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
        mock_fairx_api: niquests_mock.MockRouter,
    ) -> None:
        """Stripe checkout errors should propagate unchanged."""

        def raise_permission_error(*_: object, **__: object) -> None:
            raise stripe.error.PermissionError

        monkeypatch.setattr(
            stripe.checkout.Session, 'create', raise_permission_error
        )

        with pytest.raises(stripe.error.PermissionError):
            create_checkout_session(
                client=self.client,
                source_country='USA',
                transaction_country='DEU',
                line_items=[
                    {
                        'price_data': {
                            'unit_amount': 1000,
                            'product_data': {'name': 'Test product'},
                        },
                        'quantity': 1,
                    }
                ],
                mode='payment',
                success_url='https://example.com/success',
                cancel_url='https://example.com/cancel',
            )


@pytest.mark.parametrize('country', ['HRV', 'BGR'])
def test_convert_rejects_retired_target_currency(country: str) -> None:
    client = Client(api_key='test', stripe_api_key='sk_test')
    with pytest.raises(fairx_exceptions.StripeInvalidPriceError):
        client.stripe_update_multicurrency_prices(
            'price_test', 10, 'USA', {country}
        )
    with pytest.raises(fairx_exceptions.StripeInvalidPriceError):
        client.stripe_create_checkout_session(
            'USA',
            country,
            line_items=[{'quantity': 1, 'price_data': {'unit_amount': 1000}}],
        )
