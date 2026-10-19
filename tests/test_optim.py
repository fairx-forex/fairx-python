"""Tests for FairX Optim API — products, historical prices, recommendations,
Stripe price optimization, checkout, and onboarding helpers."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import niquests_mock as niquests_mock_module
import pytest
import stripe

from fairx import Client, exceptions, optim
from fairx.country_data import countries_for_currency
from fairx.models import (
    HistoricalPricePoint,
    OptimProduct,
    PriceRecommendation,
    StripePricePreview,
)
from fairx.stripe import format_amount_for_stripe, parse_amount_from_stripe
from tests.optim_test_fixtures import (
    BASE,
    CUSTOMER_ID,
    HISTORICAL_PRICE_DATA,
    PRICE_ID,
    PRODUCT_DATA,
    PRODUCT_ID,
)

pytest_plugins = [
    'tests.optim_test_fixtures',
    'tests.stripe_test_fixtures',
    'tests.fairx_test_fixtures',
]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Client:
    monkeypatch.setenv('FAIRX_API_KEY', 'test_key')
    monkeypatch.setenv('STRIPE_API_KEY', 'sk_test_key')
    return Client()


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------


class TestCountriesForCurrency:
    def test_known_currency_returns_country_list(self) -> None:
        countries = countries_for_currency('USD')
        assert 'USA' in countries
        assert len(countries) > 1

    def test_lookup_is_case_insensitive(self) -> None:
        assert countries_for_currency('usd') == countries_for_currency('USD')
        assert countries_for_currency('EUR') == countries_for_currency('eur')

    def test_unknown_currency_returns_empty_list(self) -> None:
        assert countries_for_currency('XYZ') == []


class TestParseAmountFromStripe:
    def test_two_decimal_currency(self) -> None:
        assert parse_amount_from_stripe(2999, 'usd') == 29.99

    def test_zero_decimal_currency(self) -> None:
        assert parse_amount_from_stripe(1000, 'jpy') == 1000.0

    def test_three_decimal_currency(self) -> None:
        assert parse_amount_from_stripe(2999, 'kwd') == 2.999

    def test_round_trip_with_format_amount_for_stripe(self) -> None:
        for amount, currency in [
            (19.99, 'usd'),
            (1000.0, 'jpy'),
            (2.999, 'kwd'),
        ]:
            assert (
                parse_amount_from_stripe(
                    format_amount_for_stripe(amount, currency), currency
                )
                == amount
            )


# ---------------------------------------------------------------------------
# Product CRUD
# ---------------------------------------------------------------------------


class TestOptimProductCRUD:
    def test_create_product(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        product = client.optim_create_product('Pro Plan', 'SaaS')
        assert isinstance(product, OptimProduct)
        assert product.product_name == 'Pro Plan'
        assert product.product_id == PRODUCT_ID

    def test_list_products(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        products = client.optim_list_products()
        assert len(products) == 1
        assert isinstance(products[0], OptimProduct)
        assert products[0].customer_id == CUSTOMER_ID
        assert isinstance(products[0].created_at, datetime)

    def test_get_product(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        product = client.optim_get_product(PRODUCT_ID)
        assert product.product_id == PRODUCT_ID
        assert product.product_category == 'SaaS'

    def test_update_product(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        product = client.optim_update_product(
            PRODUCT_ID, product_name='Updated Plan'
        )
        assert product.product_name == 'Updated Plan'

    def test_delete_product(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        client.optim_delete_product(PRODUCT_ID)  # asserts no exception raised


# ---------------------------------------------------------------------------
# Historical Price CRUD
# ---------------------------------------------------------------------------


class TestOptimHistoricalPriceCRUD:
    def test_create_historical_price(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        hp = client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            '2024-01-01T00:00:00+00:00',
            100.0,
        )
        assert isinstance(hp, HistoricalPricePoint)
        assert hp.price == 29.99
        assert hp.country_code == 'USA'
        assert isinstance(hp.start_date, datetime)

    def test_list_historical_prices(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        prices = client.optim_list_historical_prices(PRODUCT_ID)
        assert len(prices) == 1
        assert isinstance(prices[0], HistoricalPricePoint)

    def test_get_historical_price(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        hp = client.optim_get_historical_price(PRODUCT_ID, PRICE_ID)
        assert hp.price_id == PRICE_ID
        assert isinstance(hp.created_at, datetime)

    def test_update_historical_price(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        hp = client.optim_update_historical_price(
            PRODUCT_ID, PRICE_ID, price=34.99
        )
        assert hp.price == 34.99
        assert isinstance(hp.updated_at, datetime)

    def test_create_historical_price_accepts_datetime(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_json: dict[str, object] = {}

        class FakeResponse:
            @staticmethod
            def raise_for_status() -> None:
                return None

            @staticmethod
            def json() -> dict[str, object]:
                return {'result': HISTORICAL_PRICE_DATA}

        def fake_post(path: str, json: dict[str, object]) -> FakeResponse:
            captured_json.update(json)
            return FakeResponse()

        monkeypatch.setattr(client.http_client, 'post', fake_post)

        start_date = datetime(2024, 1, 1, tzinfo=timezone.utc)
        client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            start_date,
            100.0,
        )

        assert captured_json['start_date'] == '2024-01-01T00:00:00Z'

    def test_create_historical_price_normalizes_offset_timestamp(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_json: dict[str, object] = {}

        class FakeResponse:
            @staticmethod
            def raise_for_status() -> None:
                return None

            @staticmethod
            def json() -> dict[str, object]:
                return {'result': HISTORICAL_PRICE_DATA}

        def fake_post(path: str, json: dict[str, object]) -> FakeResponse:
            captured_json.update(json)
            return FakeResponse()

        monkeypatch.setattr(client.http_client, 'post', fake_post)

        client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            '2024-01-01T02:00:00+02:00',
            100.0,
        )

        assert captured_json['start_date'] == '2024-01-01T00:00:00Z'

    def test_update_historical_price_accepts_datetime(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_json: dict[str, object] = {}

        class FakeResponse:
            @staticmethod
            def raise_for_status() -> None:
                return None

            @staticmethod
            def json() -> dict[str, object]:
                return {'result': HISTORICAL_PRICE_DATA}

        def fake_put(path: str, json: dict[str, object]) -> FakeResponse:
            captured_json.update(json)
            return FakeResponse()

        monkeypatch.setattr(client.http_client, 'put', fake_put)

        start_date = datetime(2024, 1, 2, tzinfo=timezone.utc)
        client.optim_update_historical_price(
            PRODUCT_ID,
            PRICE_ID,
            start_date=start_date,
        )

        assert captured_json['start_date'] == '2024-01-02T00:00:00Z'

    def test_delete_historical_price(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        client.optim_delete_historical_price(PRODUCT_ID, PRICE_ID)


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------


class TestOptimRecommendations:
    def test_get_recommendations_returns_list(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        recs = client.optim_get_recommendations(PRODUCT_ID)
        assert len(recs) == 2
        assert all(isinstance(r, PriceRecommendation) for r in recs)

    def test_get_recommendations_country_codes(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        recs = client.optim_get_recommendations(PRODUCT_ID)
        codes = {r.country_code for r in recs}
        assert codes == {'DEU', 'USA'}

    def test_get_recommendation_single(
        self, client: Client, mock_optim_api: niquests_mock_module.MockRouter
    ) -> None:
        rec = client.optim_get_recommendation(PRODUCT_ID, 'DEU')
        assert isinstance(rec, PriceRecommendation)
        assert rec.country_code == 'DEU'
        assert rec.price_recommendation == 25.00
        assert isinstance(rec.updated_at, datetime)


class TestOptimValidation:
    def test_list_products_rejects_page_below_one(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPaginationError) as exc_info:
            client.optim_list_products(page=0)
        assert str(exc_info.value) == 'page must be at least 1; got 0'

    def test_list_recommendations_rejects_per_page_above_max(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPaginationError) as exc_info:
            client.optim_get_recommendations(PRODUCT_ID, per_page=101)
        assert (
            str(exc_info.value)
            == 'per_page must be between 1 and 100; got 101'
        )

    def test_create_historical_price_rejects_negative_price(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPriceError) as exc_info:
            client.optim_create_historical_price(
                PRODUCT_ID,
                -1.0,
                'USA',
                '2024-01-01T00:00:00+00:00',
                100.0,
            )
        assert (
            str(exc_info.value)
            == 'price must be greater than or equal to 0; got -1.0'
        )

    def test_create_historical_price_rejects_negative_counts(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidCountError) as exc_info:
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                '2024-01-01T00:00:00+00:00',
                100.0,
                impression_count=-1,
            )
        assert str(exc_info.value) == (
            'impression_count must be greater than or equal to 0; got -1'
        )

    def test_create_historical_price_rejects_nan_price(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPriceError):
            client.optim_create_historical_price(
                PRODUCT_ID,
                float('nan'),
                'USA',
                '2024-01-01T00:00:00+00:00',
                100.0,
            )

    def test_create_historical_price_rejects_nan_count(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidCountError):
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                '2024-01-01T00:00:00+00:00',
                100.0,
                impression_count=float('nan'),
            )

    def test_create_historical_price_rejects_percent_out_of_bounds(
        self, client: Client
    ) -> None:
        with pytest.raises(
            exceptions.OptimInvalidPercentAssignedVariantError
        ) as exc_info:
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                '2024-01-01T00:00:00+00:00',
                101.0,
            )
        assert str(exc_info.value) == (
            'percent_assigned_variant must be between 0 and 100; got 101.0'
        )

    def test_create_historical_price_rejects_nan_percent(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPercentAssignedVariantError):
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                '2024-01-01T00:00:00+00:00',
                float('nan'),
            )

    def test_create_historical_price_accepts_percent_bounds(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class FakeResponse:
            @staticmethod
            def raise_for_status() -> None:
                return None

            @staticmethod
            def json() -> dict[str, object]:
                return {'result': HISTORICAL_PRICE_DATA}

        monkeypatch.setattr(
            client.http_client, 'post', lambda *args, **kwargs: FakeResponse()
        )

        client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            '2024-01-01T00:00:00+00:00',
            0.0,
        )
        client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            '2024-01-01T00:00:00+00:00',
            100.0,
        )

    def test_create_historical_price_rejects_invalid_timestamp(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidTimestampError) as exc_info:
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                '2024-01-01',
                100.0,
            )
        assert str(exc_info.value) == (
            "start_date must include timezone information; got '2024-01-01'"
        )

    def test_create_historical_price_rejects_naive_datetime(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidTimestampError) as exc_info:
            client.optim_create_historical_price(
                PRODUCT_ID,
                29.99,
                'USA',
                datetime(2024, 1, 1),
                100.0,
            )
        assert str(exc_info.value) == (
            'start_date must include timezone information; got datetime.datetime(2024, 1, 1, 0, 0)'
        )


# ---------------------------------------------------------------------------
# HTTP error mapping
# ---------------------------------------------------------------------------


class TestOptimErrorMapping:
    @pytest.fixture(autouse=True)
    def setup_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv('FAIRX_API_KEY', 'test_key')
        monkeypatch.setenv('STRIPE_API_KEY', 'sk_test_key')
        self.client = Client()

    def test_401_missing_key_raises_missing_api_key_error(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/x').respond(
            json={'error': 'Missing API key'}, status_code=401
        )
        with pytest.raises(exceptions.MissingApiKeyError):
            self.client.optim_get_product('x')

    def test_401_invalid_key_raises_invalid_api_key_error(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/x').respond(
            json={'error': 'Invalid API key'}, status_code=401
        )
        with pytest.raises(exceptions.InvalidApiKeyError):
            self.client.optim_get_product('x')

    def test_402_raises_expired_api_key_error(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/x').respond(
            json={}, status_code=402
        )
        with pytest.raises(exceptions.ExpiredApiKeyError):
            self.client.optim_get_product('x')

    def test_429_raises_rate_limit_exceeded(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/x').respond(
            json={}, status_code=429
        )
        with pytest.raises(exceptions.RateLimitExceededError):
            self.client.optim_get_product('x')

    def test_404_on_product_raises_product_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/x').respond(
            json={}, status_code=404
        )
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_get_product('x')

    def test_404_on_historical_price_raises_historical_price_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/historical-prices/x'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimHistoricalPriceNotFoundError):
            self.client.optim_get_historical_price(PRODUCT_ID, 'x')

    def test_404_on_historical_price_collection_raises_product_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/x/historical-prices?page=1&per_page=20'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_list_historical_prices('x')

    def test_404_on_recommendation_raises_recommendation_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/recommendations/ZZZ'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimRecommendationNotFoundError):
            self.client.optim_get_recommendation(PRODUCT_ID, 'ZZZ')

    def test_404_on_recommendation_collection_raises_product_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/x/recommendations?page=1&per_page=20'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_get_recommendations('x')


# ---------------------------------------------------------------------------
# Stripe: preview prices
# ---------------------------------------------------------------------------


class TestFairxOptimPriceRecoForStripePreview:
    def test_preview_returns_stripe_price_previews(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        previews = client.optim_preview_fairx_price_reco_for_stripe(PRODUCT_ID)
        assert len(previews) == 2
        assert all(isinstance(p, StripePricePreview) for p in previews)

    def test_preview_sets_currency_from_country_code(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        previews = client.optim_preview_fairx_price_reco_for_stripe(PRODUCT_ID)
        by_country = {p.country_code: p for p in previews}
        assert by_country['DEU'].currency == 'eur'
        assert by_country['USA'].currency == 'usd'

    def test_preview_formats_unit_amount_for_stripe(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        previews = client.optim_preview_fairx_price_reco_for_stripe(PRODUCT_ID)
        by_country = {p.country_code: p for p in previews}
        assert by_country['DEU'].stripe_unit_amount == 2500  # €25.00 → 2500
        assert by_country['USA'].stripe_unit_amount == 2999  # $29.99 → 2999

    def test_preview_does_not_call_stripe(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_modify_calls: list,
    ) -> None:
        client.optim_preview_fairx_price_reco_for_stripe(PRODUCT_ID)
        assert len(capture_stripe_modify_calls) == 0

    def test_preview_does_not_require_stripe_api_key(
        self,
        monkeypatch: pytest.MonkeyPatch,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        monkeypatch.delenv('STRIPE_API_KEY', raising=False)

        previews = Client(
            api_key='test_key'
        ).optim_preview_fairx_price_reco_for_stripe(PRODUCT_ID)

        assert len(previews) == 2


# ---------------------------------------------------------------------------
# Stripe: apply prices
# ---------------------------------------------------------------------------


class TestOptimApplyStripePrices:
    def test_apply_calls_stripe_prices_update(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_modify_calls: list,
    ) -> None:
        client.optim_apply_stripe_prices(PRODUCT_ID, 'price_test_123')
        assert len(capture_stripe_modify_calls) == 1
        call = capture_stripe_modify_calls[0]
        assert call['price_id'] == 'price_test_123'

    def test_apply_sets_correct_currency_options(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_modify_calls: list,
    ) -> None:
        client.optim_apply_stripe_prices(PRODUCT_ID, 'price_test_123')
        currency_options = capture_stripe_modify_calls[0]['currency_options']
        assert 'eur' in currency_options
        assert 'usd' in currency_options
        # DEU recommendation is €25.00 → 2500 cents
        assert currency_options['eur']['unit_amount'] == 2500
        # USA recommendation is $29.99 → 2999 cents
        assert currency_options['usd']['unit_amount'] == 2999


# ---------------------------------------------------------------------------
# Stripe: checkout session
# ---------------------------------------------------------------------------


class TestOptimStripeCheckout:
    BASE_LINE_ITEMS = [
        {'price_data': {'product': 'prod_test', 'unit_amount': 100}}
    ]

    def test_raises_when_line_items_missing(self, client: Client) -> None:
        with pytest.raises(exceptions.StripeLineItemsMissingError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID, 'DEU', mode='payment'
            )

    def test_raises_when_price_id_included(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        with pytest.raises(exceptions.StripePriceTypeIncludedError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=[{'price': 'price_test', 'quantity': 1}],
            )

    def test_raises_when_price_data_missing(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        with pytest.raises(exceptions.StripePriceDataMissingError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=[{'quantity': 1}],
            )

    def test_raises_when_currency_included(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        with pytest.raises(exceptions.StripeCurrencyIncludedError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=[
                    {'price_data': {'product': 'p', 'currency': 'eur'}}
                ],
            )

    def test_raises_when_unit_amount_decimal_included(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        with pytest.raises(exceptions.StripeUnitAmountDecimalIncludedError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=[
                    {
                        'price_data': {
                            'product': 'p',
                            'unit_amount_decimal': '25.00',
                        }
                    }
                ],
            )

    def test_raises_when_unit_amount_included(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        """unit_amount is forbidden for optim checkout — FairX provides it."""
        with pytest.raises(exceptions.StripeUnitAmountIncludedError):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=[
                    {'price_data': {'product': 'p', 'unit_amount': 2500}}
                ],
            )

    def test_sets_currency_and_unit_amount_from_recommendation(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            PRODUCT_ID,
            'DEU',
            line_items=[{'price_data': {'product': 'prod_test'}}],
            mode='payment',
        )
        assert len(capture_stripe_checkout_create_calls) == 1
        line_item = capture_stripe_checkout_create_calls[0]['line_items'][0]
        assert line_item['price_data']['currency'] == 'eur'
        # DEU recommendation is €25.00 → 2500 cents
        assert line_item['price_data']['unit_amount'] == 2500

    def test_checkout_does_not_mutate_input_options(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        line_items = [{'price_data': {'product': 'prod_test'}}]
        metadata = {'order_id': 'order_test'}

        client.optim_stripe_create_checkout_session(
            PRODUCT_ID,
            'DEU',
            line_items=line_items,
            metadata=metadata,
            mode='payment',
            add_metadata=True,
        )

        assert line_items == [{'price_data': {'product': 'prod_test'}}]
        assert metadata == {'order_id': 'order_test'}

    def test_checkout_options_can_be_reused_after_stripe_failure(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        line_items = [{'price_data': {'product': 'prod_test'}}]

        def raise_stripe_error(_: dict[str, object]) -> None:
            msg = 'Stripe request failed'
            raise RuntimeError(msg)

        adapter = optim.StripeOptimAdapter(client.settings.stripe_api_key)
        original_create = adapter._stripe_client.checkout.sessions.create
        monkeypatch.setattr(
            adapter._stripe_client.checkout.sessions,
            'create',
            raise_stripe_error,
        )
        monkeypatch.setattr(optim, 'StripeOptimAdapter', lambda _: adapter)

        with pytest.raises(RuntimeError, match='Stripe request failed'):
            client.optim_stripe_create_checkout_session(
                PRODUCT_ID,
                'DEU',
                line_items=line_items,
                mode='payment',
            )

        assert line_items == [{'price_data': {'product': 'prod_test'}}]
        monkeypatch.setattr(
            adapter._stripe_client.checkout.sessions,
            'create',
            original_create,
        )

        client.optim_stripe_create_checkout_session(
            PRODUCT_ID,
            'DEU',
            line_items=line_items,
            mode='payment',
        )
        assert len(capture_stripe_checkout_create_calls) == 1

    def test_add_metadata_includes_fairx_fields(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            PRODUCT_ID,
            'DEU',
            line_items=[{'price_data': {'product': 'prod_test'}}],
            mode='payment',
            add_metadata=True,
        )
        metadata = capture_stripe_checkout_create_calls[0]['metadata']
        assert metadata['fairx_product_id'] == PRODUCT_ID
        assert metadata['fairx_transaction_country'] == 'DEU'

    def test_returns_created_checkout_session(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        session = client.optim_stripe_create_checkout_session(
            PRODUCT_ID,
            'DEU',
            line_items=[{'price_data': {'product': 'prod_test'}}],
            mode='payment',
        )
        assert session['id'] == 'cs_test_123'
        assert len(capture_stripe_checkout_create_calls) == 1


# ---------------------------------------------------------------------------
# Stripe: onboarding helpers
# ---------------------------------------------------------------------------


def _make_fake_stripe_price(
    unit_amount: int | None,
    currency: str,
    created: int = 1704067200,
    currency_options: dict | None = None,
) -> MagicMock:
    price = MagicMock()
    price.unit_amount = unit_amount
    price.unit_amount_decimal = None
    price.currency = currency
    price.created = created
    if currency_options is not None:
        price.currency_options = currency_options
    return price


class TestOptimOnboarding:
    @pytest.fixture(autouse=True)
    def extend_stripe_mock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Extend FakeStripeClient with products.retrieve and prices.list."""

        class FakeStripeProductsService:
            @staticmethod
            def retrieve(stripe_product_id: str) -> MagicMock:
                product = MagicMock()
                product.name = 'Stripe Product Name'
                return product

        class FakeStripePricesListResult:
            def __init__(self, prices: list[object]) -> None:
                self._prices = prices

            def auto_paging_iter(self) -> Iterator[object]:
                return iter(self._prices)

        class FakeStripePricesService:
            def __init__(self, prices: list) -> None:
                self._prices = prices
                self.list_params: dict[str, Any] | None = None

            def list(self, params: dict) -> FakeStripePricesListResult:
                self.list_params = params
                active_filter = params.get('active')
                if active_filter is True:
                    return FakeStripePricesListResult(
                        [p for p in self._prices if p.active]
                    )
                return FakeStripePricesListResult(self._prices)

            @staticmethod
            def update(price_id: str, params: dict) -> object:
                import stripe as _stripe

                return _stripe.Price.modify(price_id, **params)

        class FakeStripeCheckoutSessionsService:
            @staticmethod
            def create(params: dict) -> object:
                import stripe as _stripe

                return _stripe.checkout.Session.create(**params)

        usd_price = _make_fake_stripe_price(2999, 'usd')
        usd_price.active = True
        inactive_price = _make_fake_stripe_price(1999, 'usd')
        inactive_price.active = False

        class FakeStripeClient:
            def __init__(self, *_: object, **__: object) -> None:
                self.products = FakeStripeProductsService()
                self._all_prices = [usd_price, inactive_price]
                self.prices = FakeStripePricesService(self._all_prices)
                self.checkout = type(
                    'FakeCheckout',
                    (),
                    {'sessions': FakeStripeCheckoutSessionsService()},
                )()

        stripe_client = FakeStripeClient()
        monkeypatch.setattr(
            stripe,
            'StripeClient',
            lambda *_, **__: stripe_client,
        )
        self._usd_price = usd_price
        self._inactive_price = inactive_price
        self._stripe_client = stripe_client

    def test_create_product_from_stripe_uses_stripe_name(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        niquests_mock: niquests_mock_module.MockRouter,
    ) -> None:
        niquests_mock.post(f'{BASE}/v1/optim/products').respond(
            json={'result': PRODUCT_DATA}, status_code=200
        )
        created_args: list = []
        original = client.optim_create_product

        def capture(*args: Any, **kwargs: Any) -> OptimProduct:
            created_args.append((args, kwargs))
            return original(*args, **kwargs)

        monkeypatch.setattr(client, 'optim_create_product', capture)
        client.optim_create_product_from_stripe('prod_test', 'SaaS')
        assert created_args[0][0][0] == 'Stripe Product Name'

    def test_create_product_from_stripe_respects_name_override(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        niquests_mock: niquests_mock_module.MockRouter,
    ) -> None:
        niquests_mock.post(f'{BASE}/v1/optim/products').respond(
            json={'result': PRODUCT_DATA}, status_code=200
        )
        created_args: list = []
        original = client.optim_create_product

        def capture(*args: Any, **kwargs: Any) -> OptimProduct:
            created_args.append((args, kwargs))
            return original(*args, **kwargs)

        monkeypatch.setattr(client, 'optim_create_product', capture)
        client.optim_create_product_from_stripe(
            'prod_test', 'SaaS', product_name='My Override'
        )
        assert created_args[0][0][0] == 'My Override'

    def test_sync_stripe_prices_no_target_creates_all_usd_countries(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append(country_code)
            return HistoricalPricePoint.model_validate(
                {**HISTORICAL_PRICE_DATA, 'country_code': country_code}
            )

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )
        # only include the active USD price for this test
        self._inactive_price.unit_amount = (
            None  # disable inactive price effect
        )

        result = client.optim_sync_stripe_prices(
            PRODUCT_ID, 'prod_test', include_inactive=False
        )
        usd_countries = countries_for_currency('USD')
        assert set(calls) == set(usd_countries)
        assert len(result) == len(usd_countries)

    def test_sync_stripe_prices_expands_currency_options(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(
            client,
            'optim_create_historical_price',
            lambda *args, **kwargs: HistoricalPricePoint.model_validate(
                HISTORICAL_PRICE_DATA
            ),
        )
        self._inactive_price.unit_amount = None

        client.optim_sync_stripe_prices(PRODUCT_ID, 'prod_test')

        assert self._stripe_client.prices.list_params['expand'] == [
            'data.currency_options'
        ]

    def test_sync_stripe_prices_handles_unexpanded_price(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from stripe._price import Price

        calls: list[str] = []
        unexpanded_price = Price.construct_from(
            {
                'id': 'price_test',
                'object': 'price',
                'currency': 'usd',
                'unit_amount': 2999,
                'created': 1704067200,
            },
            stripe.api_key,
        )

        class PriceListResult:
            @staticmethod
            def auto_paging_iter() -> Iterator[Price]:
                return iter([unexpanded_price])

        class PricesService:
            @staticmethod
            def list(_: dict[str, Any]) -> PriceListResult:
                return PriceListResult()

        class StripeClient:
            def __init__(self, *_: object, **__: object) -> None:
                self.prices = PricesService()

        def fake_create_hp(*args: object, **kwargs: object) -> HistoricalPricePoint:
            calls.append(args[2])
            return HistoricalPricePoint.model_validate(HISTORICAL_PRICE_DATA)

        monkeypatch.setattr(stripe, 'StripeClient', StripeClient)
        monkeypatch.setattr(client, 'optim_create_historical_price', fake_create_hp)

        client.optim_sync_stripe_prices(PRODUCT_ID, 'prod_test')

        assert set(calls) == set(countries_for_currency('usd'))

    def test_sync_stripe_prices_with_target_countries_filters_correctly(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append(country_code)
            return HistoricalPricePoint.model_validate(
                {**HISTORICAL_PRICE_DATA, 'country_code': country_code}
            )

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )
        self._inactive_price.unit_amount = None

        # GBR uses GBP not USD, so only USA should match
        client.optim_sync_stripe_prices(
            PRODUCT_ID,
            'prod_test',
            target_countries=['USA', 'GBR'],
            include_inactive=False,
        )
        assert calls == ['USA']

    def test_sync_stripe_prices_reads_currency_options(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append(country_code)
            return HistoricalPricePoint.model_validate(
                {**HISTORICAL_PRICE_DATA, 'country_code': country_code}
            )

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )

        # patch the price to also have EUR in currency_options
        eur_opts = MagicMock()
        eur_opts.unit_amount = 2300
        self._usd_price.currency_options = {'eur': eur_opts}
        self._inactive_price.unit_amount = None

        client.optim_sync_stripe_prices(
            PRODUCT_ID,
            'prod_test',
            target_countries=['USA', 'DEU'],
            include_inactive=False,
        )
        assert 'USA' in calls
        assert 'DEU' in calls

    def test_sync_stripe_prices_reads_base_decimal_amount(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[float] = []
        self._usd_price.unit_amount = None
        self._usd_price.unit_amount_decimal = '2999.5'
        self._inactive_price.unit_amount = None

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append(price)
            return HistoricalPricePoint.model_validate(HISTORICAL_PRICE_DATA)

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )

        client.optim_sync_stripe_prices(
            PRODUCT_ID,
            'prod_test',
            target_countries=['USA'],
            include_inactive=False,
        )

        assert calls == [29.995]

    def test_sync_stripe_prices_reads_decimal_currency_option(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[tuple[str, float]] = []
        eur_opts = MagicMock()
        eur_opts.unit_amount = None
        eur_opts.unit_amount_decimal = '2300.5'
        self._usd_price.currency_options = {'eur': eur_opts}
        self._inactive_price.unit_amount = None

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append((country_code, price))
            return HistoricalPricePoint.model_validate(HISTORICAL_PRICE_DATA)

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )

        client.optim_sync_stripe_prices(
            PRODUCT_ID,
            'prod_test',
            target_countries=['DEU'],
            include_inactive=False,
        )

        assert calls == [('DEU', 23.005)]

    def test_sync_stripe_prices_include_inactive_false_skips_inactive(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[tuple[str, float]] = []

        def fake_create_hp(
            product_id: str,
            price: float,
            country_code: str,
            start_date: str,
            pct: float,
            **kwargs: Any,
        ) -> HistoricalPricePoint:
            calls.append((country_code, price))
            return HistoricalPricePoint.model_validate(
                {**HISTORICAL_PRICE_DATA, 'country_code': country_code}
            )

        monkeypatch.setattr(
            client, 'optim_create_historical_price', fake_create_hp
        )
        self._usd_price.currency_options = {}
        self._inactive_price.currency_options = {}

        client.optim_sync_stripe_prices(
            PRODUCT_ID,
            'prod_test',
            target_countries=['USA'],
            include_inactive=False,
        )
        # only the active price ($29.99) should produce a record, not the inactive ($19.99)
        prices_created = [price for _, price in calls]
        assert all(p == 29.99 for p in prices_created)
        assert 19.99 not in prices_created
