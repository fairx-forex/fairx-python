"""Tests for FairX Optim API — products, historical prices, recommendations,
Stripe price optimization, checkout, and onboarding helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock

import niquests_mock as niquests_mock_module
import pytest
import stripe

from pydantic import ValidationError

from fairx import Client, build_checkout_cart, exceptions, optim
from fairx.country_data import (
    COUNTRY_DATA,
    alpha3_country_code,
    countries_for_currency,
)
from fairx.models import (
    CheckoutCart,
    CheckoutItem,
    HistoricalPricePoint,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
    ProductMapping,
    StripeCurrencyOptionCandidate,
)
from fairx.stripe import format_amount_for_stripe, parse_amount_from_stripe
from tests.optim_test_fixtures import (
    BASE,
    CUSTOMER_ID,
    HISTORICAL_PRICE_DATA,
    PRICE_ID,
    PRODUCT_ID,
    RECOMMENDATION_DEU,
    RECOMMENDATION_USA,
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


class TestAlpha3CountryCode:
    def test_alpha3_is_returned_normalized(self) -> None:
        assert alpha3_country_code('deu') == 'DEU'

    def test_alpha2_is_converted(self) -> None:
        assert alpha3_country_code('us') == 'USA'
        assert alpha3_country_code(' DE ') == 'DEU'

    def test_unknown_code_returns_none(self) -> None:
        assert alpha3_country_code('ZZ') is None
        assert alpha3_country_code('ZZZ') is None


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
        assert 'impression_count' not in captured_json
        assert 'sales_count' not in captured_json

    def test_create_historical_price_includes_supplied_counts(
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
            '2024-01-01T00:00:00Z',
            100.0,
            impression_count=12,
            sales_count=3,
        )

        assert captured_json['impression_count'] == 12
        assert captured_json['sales_count'] == 3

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

    def test_create_historical_price_sends_only_supported_fields(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured_json: dict[str, object] = {}
        captured_options: dict[str, object] = {}

        class FakeResponse:
            @staticmethod
            def raise_for_status() -> None:
                return None

            @staticmethod
            def json() -> dict[str, object]:
                return {'result': HISTORICAL_PRICE_DATA}

        def fake_post(
            path: str,
            *,
            json: dict[str, object],
            **options: object,
        ) -> FakeResponse:
            captured_json.update(json)
            captured_options.update(options)
            return FakeResponse()

        monkeypatch.setattr(client.http_client, 'post', fake_post)

        client.optim_create_historical_price(
            PRODUCT_ID,
            29.99,
            'USA',
            '2024-01-01T00:00:00Z',
            100.0,
        )

        assert captured_json == {
            'price': 29.99,
            'country_code': 'USA',
            'start_date': '2024-01-01T00:00:00Z',
            'percent_assigned_variant': 100.0,
        }
        assert captured_options == {}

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

    def test_get_recommendations_for_countries(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        requested: list[str] = []

        def get_recommendation(
            product_id: str, country_code: str
        ) -> PriceRecommendation:
            requested.append(country_code)
            data = (
                RECOMMENDATION_DEU
                if country_code == 'DEU'
                else RECOMMENDATION_USA
            )
            return PriceRecommendation.model_validate(data)

        monkeypatch.setattr(
            client, 'optim_get_recommendation', get_recommendation
        )

        recommendations = client.optim_get_recommendations_for_countries(
            PRODUCT_ID, ['usa', 'deu', 'USA', 'DEU']
        )

        assert requested == ['USA', 'DEU']
        assert list(recommendations) == ['USA', 'DEU']
        assert recommendations['USA'].country_code == 'USA'
        assert recommendations['DEU'].country_code == 'DEU'

    def test_get_recommendations_for_more_than_one_page_of_same_currency(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        country_codes = countries_for_currency('EUR')
        assert len(country_codes) > 20
        requested: list[str] = []

        def get_recommendation(
            product_id: str, country_code: str
        ) -> PriceRecommendation:
            requested.append(country_code)
            return PriceRecommendation.model_validate(
                {
                    **RECOMMENDATION_DEU,
                    'country_code': country_code,
                    'price_recommendation': float(len(requested)),
                }
            )

        monkeypatch.setattr(
            client, 'optim_get_recommendation', get_recommendation
        )

        recommendations_by_country = (
            client.optim_get_recommendations_for_countries(
                PRODUCT_ID, country_codes
            )
        )
        candidates = client.optim_preview_stripe_prices(
            list(recommendations_by_country.values())
        )

        assert requested == country_codes
        assert list(recommendations_by_country) == country_codes
        assert len(candidates) == 1
        assert candidates[0].currency == 'eur'
        assert candidates[0].countries == country_codes

    def test_get_recommendations_paginates_before_currency_aggregation(
        self,
        client: Client,
        niquests_mock: niquests_mock_module.MockRouter,
    ) -> None:
        euro_countries = countries_for_currency('EUR')
        other_countries = [
            country_code
            for country_code in COUNTRY_DATA
            if country_code not in euro_countries
        ][: 101 - len(euro_countries)]
        country_codes = [
            *euro_countries[:-1],
            *other_countries,
            euro_countries[-1],
        ]
        prices = {
            country_code: float(index + 1)
            for index, country_code in enumerate(country_codes)
        }
        recommendation_data = [
            {
                **RECOMMENDATION_DEU,
                'country_code': country_code,
                'price_recommendation': prices[country_code],
            }
            for country_code in country_codes
        ]
        recommendations_url = (
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/recommendations'
        )
        niquests_mock.get(
            f'{recommendations_url}?page=1&per_page=100'
        ).respond(
            json={
                'success': True,
                'result': recommendation_data[:100],
                'result_info': {
                    'count': 100,
                    'page': 1,
                    'per_page': 100,
                    'total_count': 101,
                },
            },
            status_code=200,
        )
        niquests_mock.get(
            f'{recommendations_url}?page=2&per_page=100'
        ).respond(
            json={
                'success': True,
                'result': recommendation_data[100:],
                'result_info': {
                    'count': 1,
                    'page': 2,
                    'per_page': 100,
                    'total_count': 101,
                },
            },
            status_code=200,
        )

        recommendations = client.optim_get_recommendations(PRODUCT_ID)
        candidates = client.optim_preview_stripe_prices(
            [
                rec
                for rec in recommendations
                if rec.country_code in euro_countries
            ]
        )
        euro_candidate = next(
            candidate
            for candidate in candidates
            if candidate.currency == 'eur'
        )
        euro_population = sum(
            COUNTRY_DATA[country_code]['population']
            for country_code in euro_countries
        )
        expected_euro_price = (
            sum(
                prices[country_code] * COUNTRY_DATA[country_code]['population']
                for country_code in euro_countries
            )
            / euro_population
        )

        assert len(recommendations) == 101
        assert euro_candidate.countries == euro_countries
        assert euro_candidate.recommended_price == pytest.approx(
            expected_euro_price
        )

    def test_get_recommendations_filters_by_country_code(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        recommendations = client.optim_get_recommendations(
            PRODUCT_ID, country_code='DEU'
        )

        assert [rec.country_code for rec in recommendations] == ['DEU']


class TestOptimValidation:
    def test_list_products_rejects_page_below_one(
        self, client: Client
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidPaginationError) as exc_info:
            client.optim_list_products(page=0)
        assert str(exc_info.value) == 'page must be at least 1; got 0'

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
        niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
            json={'error': 'Missing API key'}, status_code=401
        )
        with pytest.raises(exceptions.MissingApiKeyError):
            self.client.optim_get_product(PRODUCT_ID)

    def test_401_invalid_key_raises_invalid_api_key_error(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
            json={'error': 'Invalid API key'}, status_code=401
        )
        with pytest.raises(exceptions.InvalidApiKeyError):
            self.client.optim_get_product(PRODUCT_ID)

    def test_402_raises_expired_api_key_error(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
            json={}, status_code=402
        )
        with pytest.raises(exceptions.ExpiredApiKeyError):
            self.client.optim_get_product(PRODUCT_ID)

    def test_429_raises_rate_limit_exceeded(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
            json={}, status_code=429
        )
        with pytest.raises(exceptions.RateLimitExceededError):
            self.client.optim_get_product(PRODUCT_ID)

    def test_404_on_product_raises_product_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(f'{BASE}/v1/optim/products/{PRODUCT_ID}').respond(
            json={}, status_code=404
        )
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_get_product(PRODUCT_ID)

    def test_404_on_historical_price_raises_historical_price_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/historical-prices/{PRICE_ID}'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimHistoricalPriceNotFoundError):
            self.client.optim_get_historical_price(PRODUCT_ID, PRICE_ID)

    def test_404_on_historical_price_collection_raises_product_not_found(
        self, niquests_mock: niquests_mock_module.MockRouter
    ) -> None:
        niquests_mock.get(
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/historical-prices?page=1&per_page=20'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_list_historical_prices(PRODUCT_ID)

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
            f'{BASE}/v1/optim/products/{PRODUCT_ID}/recommendations?page=1&per_page=100'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_get_recommendations(PRODUCT_ID)


# ---------------------------------------------------------------------------
# Stripe: preview prices
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('country', 'currency', 'price', 'encoded'),
    [('ISL', 'isk', 5.25, 500), ('UGA', 'ugx', 5.5, 600)],
)
def test_whole_unit_stripe_price_through_checkout_and_publication(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
    capture_stripe_checkout_create_calls: list,
    capture_stripe_modify_calls: list,
    country: str,
    currency: str,
    price: float,
    encoded: int,
) -> None:
    recommendation = PriceRecommendation.model_validate(
        {
            **RECOMMENDATION_DEU,
            'country_code': country,
            'price_recommendation': price,
        }
    )
    monkeypatch.setattr(
        client, 'optim_get_recommendation', lambda *_: recommendation
    )
    cart = CheckoutCart(
        country_code=country,
        items=(
            CheckoutItem(
                stripe_product_id='prod_a', fairx_product_id=PRODUCT_ID
            ),
        ),
    )
    client.optim_stripe_create_checkout_session(cart, mode='payment')
    data = capture_stripe_checkout_create_calls[0]['line_items'][0][
        'price_data'
    ]
    assert (data['currency'], data['unit_amount']) == (currency, encoded)

    candidates = client.optim_preview_stripe_prices([recommendation])
    assert candidates[0].stripe_unit_amount == encoded
    record = MagicMock()
    monkeypatch.setattr(
        client, 'optim_list_historical_prices', lambda *_, **__: []
    )
    monkeypatch.setattr(client, 'optim_create_historical_price', record)
    client.optim_apply_stripe_prices('price_a', candidates)
    assert capture_stripe_modify_calls[0]['currency_options'][currency] == {
        'unit_amount': encoded,
    }
    assert record.call_args.args[:3] == (PRODUCT_ID, encoded / 100, country)

    stale = candidates[0].model_copy(update={'stripe_unit_amount': 525})
    with pytest.raises(
        exceptions.OptimInvalidPriceError, match='multiples of 100'
    ):
        client.optim_apply_stripe_prices('price_a', [stale])
    assert len(capture_stripe_modify_calls) == 1


@pytest.mark.parametrize(
    ('country', 'currency'), [('BGR', 'bgn'), ('HRV', 'hrk')]
)
def test_retired_stripe_currency(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
    country: str,
    currency: str,
) -> None:
    assert country in countries_for_currency(currency)
    assert country not in countries_for_currency('eur')
    recommendation = PriceRecommendation.model_validate(
        {**RECOMMENDATION_DEU, 'country_code': country}
    )
    get_recommendation = MagicMock(return_value=recommendation)
    monkeypatch.setattr(client, 'optim_get_recommendation', get_recommendation)
    stripe_client = MagicMock()
    monkeypatch.setattr(stripe, 'StripeClient', stripe_client)
    history = MagicMock()
    monkeypatch.setattr(client, 'optim_create_historical_price', history)
    cart = CheckoutCart(
        country_code=country,
        items=(
            CheckoutItem(
                stripe_product_id='prod_test', fairx_product_id=PRODUCT_ID
            ),
        ),
    )
    error = exceptions.OptimInvalidPriceError
    message = f'Stripe no longer accepts {currency.upper()}'
    with pytest.raises(error, match=message):
        client.optim_stripe_create_checkout_session(cart, mode='payment')
    with pytest.raises(error, match=message):
        client.optim_preview_stripe_prices([recommendation])

    approved = client.optim_preview_stripe_prices(
        [PriceRecommendation.model_validate(RECOMMENDATION_USA)]
    )
    for saved_currency in (currency, 'eur'):
        saved = approved[0].model_copy(
            update={'currency': saved_currency, 'countries': [country]}
        )
        with pytest.raises(error, match=message):
            client.optim_apply_stripe_prices('price_test', [*approved, saved])
    get_recommendation.assert_not_called()
    assert stripe_client.return_value.mock_calls == []
    history.assert_not_called()


class TestFairxOptimPriceRecoForStripePreview:
    def test_preview_returns_stripe_currency_option_previews(
        self,
        client: Client,
    ) -> None:
        recommendations = [
            PriceRecommendation.model_validate(RECOMMENDATION_DEU),
            PriceRecommendation.model_validate(RECOMMENDATION_USA),
        ]
        previews = client.optim_preview_stripe_prices(recommendations)
        assert len(previews) == 2
        assert all(
            isinstance(p, StripeCurrencyOptionCandidate) for p in previews
        )
        assert all(p.product_id == PRODUCT_ID for p in previews)

    def test_preview_groups_countries_by_currency(
        self,
        client: Client,
    ) -> None:
        recommendations = [
            PriceRecommendation.model_validate(RECOMMENDATION_DEU),
            PriceRecommendation.model_validate(RECOMMENDATION_USA),
        ]
        previews = client.optim_preview_stripe_prices(recommendations)
        by_currency = {preview.currency: preview for preview in previews}
        assert by_currency['eur'].countries == ['DEU']
        assert by_currency['usd'].countries == ['USA']

    def test_preview_formats_unit_amount_for_stripe(
        self,
        client: Client,
    ) -> None:
        recommendations = [
            PriceRecommendation.model_validate(RECOMMENDATION_DEU),
            PriceRecommendation.model_validate(RECOMMENDATION_USA),
        ]
        previews = client.optim_preview_stripe_prices(recommendations)
        by_currency = {preview.currency: preview for preview in previews}
        assert by_currency['eur'].stripe_unit_amount == 2500
        assert by_currency['usd'].stripe_unit_amount == 2999

    def test_preview_does_not_fetch_recommendations(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def unexpected_fetch(*args: object, **kwargs: object) -> None:
            pytest.fail('preview must use caller-held recommendations')

        monkeypatch.setattr(
            client, 'optim_get_recommendations', unexpected_fetch
        )
        recommendation = PriceRecommendation.model_validate(RECOMMENDATION_DEU)
        previews = client.optim_preview_stripe_prices([recommendation])
        assert [preview.currency for preview in previews] == ['eur']

    def test_preview_does_not_require_stripe_api_key(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv('STRIPE_API_KEY', raising=False)

        recommendation = PriceRecommendation.model_validate(RECOMMENDATION_DEU)
        previews = Client(api_key='test_key').optim_preview_stripe_prices(
            [recommendation]
        )

        assert len(previews) == 1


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
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )
        records = client.optim_apply_stripe_prices(
            'price_test_123', candidates
        )
        assert len(capture_stripe_modify_calls) == 1
        call = capture_stripe_modify_calls[0]
        assert call['price_id'] == 'price_test_123'
        assert len(records) == 1

    def test_apply_sets_correct_currency_options(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_modify_calls: list,
    ) -> None:
        recommendations = [
            PriceRecommendation.model_validate(RECOMMENDATION_DEU),
            PriceRecommendation.model_validate(RECOMMENDATION_USA),
        ]
        candidates = client.optim_preview_stripe_prices(recommendations)
        client.optim_apply_stripe_prices('price_test_123', candidates)
        currency_options = capture_stripe_modify_calls[0]['currency_options']
        assert 'eur' in currency_options
        assert 'usd' in currency_options
        # DEU recommendation is €25.00 → 2500 cents
        assert currency_options['eur']['unit_amount'] == 2500
        # USA recommendation is $29.99 → 2999 cents
        assert currency_options['usd']['unit_amount'] == 2999

    def test_apply_uses_only_approved_candidates_and_does_not_fetch(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        def unexpected_fetch(*args: object, **kwargs: object) -> None:
            pytest.fail('apply must not fetch FairX recommendations')

        monkeypatch.setattr(
            client, 'optim_get_recommendations', unexpected_fetch
        )
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )
        client.optim_apply_stripe_prices('price_test_123', candidates)

        assert set(capture_stripe_modify_calls[0]['currency_options']) == {
            'eur'
        }

    def test_apply_records_historical_prices_after_stripe_success(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

        def capture(*args: object, **kwargs: object) -> HistoricalPricePoint:
            assert capture_stripe_modify_calls
            calls.append((args, kwargs))
            return HistoricalPricePoint.model_validate(HISTORICAL_PRICE_DATA)

        monkeypatch.setattr(client, 'optim_create_historical_price', capture)
        recommendations = [
            PriceRecommendation.model_validate(RECOMMENDATION_DEU),
            PriceRecommendation.model_validate(
                {
                    **RECOMMENDATION_DEU,
                    'country_code': 'FRA',
                    'price_recommendation': 30.0,
                }
            ),
            PriceRecommendation.model_validate(RECOMMENDATION_USA),
        ]
        candidates = client.optim_preview_stripe_prices(recommendations)

        records = client.optim_apply_stripe_prices(
            'price_test_123',
            candidates,
        )

        stripe_currency_options = capture_stripe_modify_calls[0][
            'currency_options'
        ]
        candidate_prices = {
            currency: parse_amount_from_stripe(option['unit_amount'], currency)
            for currency, option in stripe_currency_options.items()
        }
        assert len(records) == 3
        assert {(args[1], args[2]) for args, kwargs in calls} == {
            (candidate_prices['eur'], 'DEU'),
            (candidate_prices['eur'], 'FRA'),
            (candidate_prices['usd'], 'USA'),
        }
        assert all(
            'impression_count' not in kwargs and 'sales_count' not in kwargs
            for _, kwargs in calls
        )

    def test_same_day_reversal_creates_a_new_observation(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        now = datetime.now(timezone.utc)
        original = HistoricalPricePoint.model_validate(
            {
                **HISTORICAL_PRICE_DATA,
                'country_code': 'DEU',
                'price': 25,
                'start_date': now - timedelta(minutes=2),
            }
        )
        newer = original.model_copy(
            update={
                'price': 30,
                'start_date': now - timedelta(minutes=1),
            }
        )
        history = [newer, original]

        def list_history(
            product_id: str, *, per_page: int, **kwargs: object
        ) -> list[HistoricalPricePoint]:
            return history[:per_page]

        record = MagicMock(return_value=original)
        monkeypatch.setattr(
            client, 'optim_list_historical_prices', list_history
        )
        monkeypatch.setattr(client, 'optim_create_historical_price', record)
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )
        client.optim_apply_stripe_prices('price_test', candidates)
        assert capture_stripe_modify_calls[0]['currency_options']['eur'] == {
            'unit_amount': 2500,
        }
        record.assert_called_once()
        assert record.call_args.args[:3] == (PRODUCT_ID, 25, 'DEU')

    @pytest.mark.parametrize('write_committed', [False, True])
    def test_resume_partial_publication_after_a_newer_price(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
        *,
        write_committed: bool,
    ) -> None:
        prices: list[HistoricalPricePoint] = []
        start = datetime(2026, 1, 1, 23, 58, tzinfo=timezone.utc)
        clock = MagicMock()
        clock.now.side_effect = [
            start + timedelta(minutes=i) for i in range(3)
        ]
        monkeypatch.setattr(optim, 'datetime', clock)

        def list_history(
            product_id: str,
            *,
            country_code: str,
            page: int,
            per_page: int,
            **kwargs: object,
        ) -> list[HistoricalPricePoint]:
            rows = sorted(
                (p for p in prices if p.country_code == country_code),
                key=lambda p: p.start_date,
                reverse=True,
            )
            return rows[(page - 1) * per_page : page * per_page]

        attempts = []

        def create_history(
            product_id: str,
            price: float,
            country_code: str,
            start_date: datetime,
            percent_assigned_variant: float,
        ) -> HistoricalPricePoint:
            point = HistoricalPricePoint.model_validate(
                {
                    **HISTORICAL_PRICE_DATA,
                    'product_id': product_id,
                    'country_code': country_code,
                    'price': price,
                    'start_date': start_date,
                    'percent_assigned_variant': percent_assigned_variant,
                }
            )
            lost = (price, country_code) == (
                25,
                'FRA',
            ) and point not in attempts
            attempts.append(point)
            if not lost or write_committed:
                prices.append(point)
            if lost:
                msg = 'Lost history response'
                raise TimeoutError(msg)
            return point

        monkeypatch.setattr(
            client, 'optim_list_historical_prices', list_history
        )
        monkeypatch.setattr(
            client, 'optim_create_historical_price', create_history
        )
        initial = StripeCurrencyOptionCandidate(
            product_id=PRODUCT_ID,
            currency='eur',
            countries=['DEU', 'FRA'],
            recommended_price=30,
            stripe_unit_amount=3000,
        )
        reduced = initial.model_copy(
            update={'recommended_price': 25, 'stripe_unit_amount': 2500}
        )

        # The second €30 must remain visible even if the intervening €25
        # POST failed before the server committed it.
        client.optim_apply_stripe_prices('price_test', [initial])
        with pytest.raises(exceptions.OptimPublicationHistoryError) as error:
            client.optim_apply_stripe_prices('price_test', [reduced])
        assert isinstance(error.value.__cause__, TimeoutError)
        saved = error.value.publication.model_dump_json()
        client.optim_apply_stripe_prices('price_test', [initial])
        publication = OptimPricePublication.model_validate_json(saved)
        recorded = client.optim_record_published_prices(publication)
        assert client.optim_record_published_prices(publication) == recorded
        assert [p.country_code for p in recorded] == ['DEU', 'FRA']
        for country in ('DEU', 'FRA'):
            assert sorted(
                (p.start_date, p.price)
                for p in prices
                if p.country_code == country
            ) == [
                (start + timedelta(minutes=i), price)
                for i, price in enumerate((30, 25, 30))
            ]
        assert [
            call['currency_options']['eur']['unit_amount']
            for call in capture_stripe_modify_calls
        ] == [3000, 2500, 3000]
        assert len(attempts) == (6 if write_committed else 7)

    def test_receipt_reconciles_beyond_first_history_page(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )
        publication = client.optim_publish_stripe_prices(
            'price_test', candidates
        )
        existing = HistoricalPricePoint.model_validate(
            {
                **HISTORICAL_PRICE_DATA,
                'country_code': 'DEU',
                'price': 25,
                'start_date': publication.published_at,
            }
        )
        newer = existing.model_copy(
            update={'start_date': existing.start_date + timedelta(days=1)}
        )
        lookup = MagicMock(side_effect=[[newer], [newer] * 100, [existing]])
        monkeypatch.setattr(client, 'optim_list_historical_prices', lookup)
        assert client.optim_record_published_prices(publication) == [existing]
        assert [
            (c.kwargs['page'], c.kwargs['per_page'])
            for c in lookup.call_args_list
        ] == [(1, 1), (1, 100), (2, 100)]
        assert len(capture_stripe_modify_calls) == 1

    def test_replay_finds_fractional_timestamp_after_whole_second(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        whole = '2026-11-29T10:00:00Z'
        fractional = '2026-11-29T10:00:00.500000Z'
        publication = OptimPricePublication.model_validate(
            {
                'published_at': fractional,
                'product_id': PRODUCT_ID,
                'percent_assigned_variant': 100,
                'prices': [{'country_code': 'DEU', 'price': 25}],
            }
        )
        rows = [
            HistoricalPricePoint.model_validate(
                {
                    **HISTORICAL_PRICE_DATA,
                    'country_code': 'DEU',
                    'start_date': timestamp,
                    'price': price,
                }
            )
            for timestamp, price in sorted(
                [(fractional, 25), (whole, 30)], reverse=True
            )
        ]
        lookup = MagicMock(side_effect=[rows[:1], rows])
        create = MagicMock()
        monkeypatch.setattr(client, 'optim_list_historical_prices', lookup)
        monkeypatch.setattr(client, 'optim_create_historical_price', create)
        assert client.optim_record_published_prices(publication) == [rows[1]]
        create.assert_not_called()

    def test_stripe_failure_does_not_record_history(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def fail_stripe_update(*args: object, **kwargs: object) -> None:
            msg = 'Stripe update failed'
            raise RuntimeError(msg)

        calls: list[tuple[object, ...]] = []

        def capture_history(*args: object, **kwargs: object) -> None:
            calls.append(args)

        monkeypatch.setattr(stripe.Price, 'modify', fail_stripe_update)
        monkeypatch.setattr(
            client, 'optim_create_historical_price', capture_history
        )
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )

        with pytest.raises(RuntimeError, match='Stripe update failed'):
            client.optim_apply_stripe_prices('price_test_123', candidates)

        assert calls == []

    @pytest.mark.parametrize(
        'updates',
        [
            {'product_id': 'invalid'},
            {'countries': ['ZZZ']},
            {'countries': ['USA', 'usa']},
            {'countries': ['DEU']},
            {'currency': 'EUR'},
            {'stripe_unit_amount': -1},
            {'stripe_unit_amount': True},
            {'recommended_price': float('nan')},
        ],
    )
    def test_invalid_batch_never_reaches_either_provider(
        self,
        client: Client,
        capture_stripe_modify_calls: list,
        monkeypatch: pytest.MonkeyPatch,
        updates: dict,
    ) -> None:
        candidates = client.optim_preview_stripe_prices(
            [
                PriceRecommendation.model_validate(RECOMMENDATION_DEU),
                PriceRecommendation.model_validate(RECOMMENDATION_USA),
            ]
        )
        candidates[1] = candidates[1].model_copy(update=updates)
        history = MagicMock()
        monkeypatch.setattr(client, 'optim_list_historical_prices', history)
        with pytest.raises((ValueError, exceptions.OptimValidationError)):
            client.optim_apply_stripe_prices('price_test', candidates)
        assert capture_stripe_modify_calls == []
        history.assert_not_called()

    @pytest.mark.parametrize(
        'product_id',
        [
            '11111111-1111-1111-1111-111111111111',
            '11111111-1111-9111-8111-111111111111',
        ],
    )
    def test_invalid_uuid_cannot_publish(
        self,
        client: Client,
        product_id: str,
        capture_stripe_modify_calls: list,
    ) -> None:
        candidate = StripeCurrencyOptionCandidate(
            product_id=product_id,
            currency='eur',
            countries=['DEU'],
            recommended_price=25,
            stripe_unit_amount=2500,
        )
        with pytest.raises(exceptions.OptimValidationError, match='UUID'):
            client.optim_apply_stripe_prices('price_test', [candidate])
        assert capture_stripe_modify_calls == []

    def test_apply_normalises_restored_candidate(
        self,
        client: Client,
        capture_stripe_modify_calls: list,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        candidate = StripeCurrencyOptionCandidate(
            product_id=PRODUCT_ID.upper(),
            currency='EUR',
            countries=['deu'],
            recommended_price=25,
            stripe_unit_amount=2500,
        )
        create = MagicMock()
        monkeypatch.setattr(client, 'optim_create_historical_price', create)
        monkeypatch.setattr(
            client, 'optim_list_historical_prices', MagicMock(return_value=[])
        )
        client.optim_apply_stripe_prices('price_test', [candidate])
        assert capture_stripe_modify_calls[0]['currency_options'] == {
            'eur': {'unit_amount': 2500}
        }
        assert create.call_args.args[:3] == (PRODUCT_ID, 25, 'DEU')
        assert candidate.countries == ['deu']

    def test_apply_rejects_candidates_from_multiple_products(
        self,
        client: Client,
        capture_stripe_modify_calls: list,
    ) -> None:
        candidate = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )[0]
        other_candidate = candidate.model_copy(
            update={'currency': 'usd', 'product_id': PRICE_ID}
        )

        with pytest.raises(ValueError, match='one FairX product'):
            client.optim_apply_stripe_prices(
                'price_test_123',
                [candidate, other_candidate],
            )

        assert capture_stripe_modify_calls == []


# ---------------------------------------------------------------------------
# Stripe: checkout session
# ---------------------------------------------------------------------------


class TestOptimStripeCheckout:
    OTHER_PRODUCT_ID = '7f3a1234-0000-4000-a000-000000000009'
    PRICES = {PRODUCT_ID: 25.0, OTHER_PRODUCT_ID: 10.0}
    ITEM = CheckoutItem(
        stripe_product_id='prod_test',
        fairx_product_id=PRODUCT_ID,
    )
    CART = CheckoutCart(country_code='DEU', items=[ITEM])

    @pytest.fixture
    def fetches(
        self, client: Client, monkeypatch: pytest.MonkeyPatch
    ) -> list[tuple[str, str]]:
        """Replace FairX recommendation reads and record each request."""
        calls: list[tuple[str, str]] = []

        def get_recommendation(
            product_id: str, country_code: str
        ) -> PriceRecommendation:
            calls.append((product_id, country_code))
            if product_id not in self.PRICES:
                raise exceptions.OptimRecommendationNotFoundError
            return PriceRecommendation.model_validate(
                {
                    **RECOMMENDATION_DEU,
                    'product_id': product_id,
                    'country_code': country_code,
                    'price_recommendation': self.PRICES[product_id],
                }
            )

        monkeypatch.setattr(
            client, 'optim_get_recommendation', get_recommendation
        )
        return calls

    def test_prices_line_item_from_fairx_recommendation(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            CheckoutCart(
                country_code='DEU',
                items=[
                    CheckoutItem(
                        stripe_product_id='prod_test',
                        fairx_product_id=PRODUCT_ID,
                        quantity=2,
                    )
                ],
            ),
            mode='payment',
        )
        assert len(capture_stripe_checkout_create_calls) == 1
        payload = capture_stripe_checkout_create_calls[0]
        assert set(payload) == {'line_items', 'mode'}
        # DEU recommendation is €25.00 → 2500 cents
        assert payload['line_items'] == [
            {
                'price_data': {
                    'product': 'prod_test',
                    'currency': 'eur',
                    'unit_amount': 2500,
                },
                'quantity': 2,
            }
        ]

    def test_accepts_alpha2_country_code(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            CheckoutCart(country_code='de', items=[self.ITEM]),
            mode='payment',
        )
        assert fetches == [(PRODUCT_ID, 'DEU')]

    def test_prices_each_item_and_reads_each_product_once(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            CheckoutCart(
                country_code='DEU',
                items=[
                    self.ITEM,
                    CheckoutItem(
                        stripe_product_id='prod_other',
                        fairx_product_id=self.OTHER_PRODUCT_ID,
                        quantity=3,
                    ),
                    CheckoutItem(
                        stripe_product_id='prod_again',
                        fairx_product_id=PRODUCT_ID,
                    ),
                ],
            ),
            mode='payment',
        )
        assert fetches == [
            (PRODUCT_ID, 'DEU'),
            (self.OTHER_PRODUCT_ID, 'DEU'),
        ]
        line_items = capture_stripe_checkout_create_calls[0]['line_items']
        assert [
            (
                line_item['price_data']['product'],
                line_item['price_data']['unit_amount'],
                line_item['quantity'],
            )
            for line_item in line_items
        ] == [
            ('prod_test', 2500, 1),
            ('prod_other', 1000, 3),
            ('prod_again', 2500, 1),
        ]

    def test_missing_recommendation_creates_no_session(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        missing_product_id = '7f3a1234-0000-4000-a000-0000000000ff'
        with pytest.raises(
            exceptions.OptimRecommendationNotFoundError,
            match=f'{missing_product_id}.*DEU',
        ):
            client.optim_stripe_create_checkout_session(
                CheckoutCart(
                    country_code='DEU',
                    items=[
                        self.ITEM,
                        CheckoutItem(
                            stripe_product_id='prod_missing',
                            fairx_product_id=missing_product_id,
                        ),
                    ],
                ),
                mode='payment',
            )
        assert capture_stripe_checkout_create_calls == []

    @pytest.mark.parametrize(
        'extra',
        [
            {'mode': 'subscription'},
            {},
            {'mode': 'payment', 'line_items': [{'price': 'price_x'}]},
        ],
    )
    def test_invalid_stripe_params_are_rejected_before_any_request(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
        extra: dict[str, Any],
    ) -> None:
        with pytest.raises(exceptions.OptimInvalidCheckoutError):
            client.optim_stripe_create_checkout_session(self.CART, **extra)
        assert fetches == []
        assert capture_stripe_checkout_create_calls == []

    def test_missing_stripe_key_is_rejected_before_any_request(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        monkeypatch.setenv('FAIRX_API_KEY', 'test_key')
        monkeypatch.delenv('STRIPE_API_KEY', raising=False)
        no_stripe_client = Client()
        calls: list[tuple[str, str]] = []
        monkeypatch.setattr(
            no_stripe_client,
            'optim_get_recommendation',
            lambda *args: calls.append(args),
        )
        with pytest.raises(exceptions.StripeMissingApiKeyError):
            no_stripe_client.optim_stripe_create_checkout_session(
                self.CART, mode='payment'
            )
        assert calls == []

    def test_checkout_does_not_mutate_inputs(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        metadata = {'order_id': 'order_test'}

        client.optim_stripe_create_checkout_session(
            self.CART, metadata=metadata, mode='payment'
        )

        assert CheckoutCart(country_code='DEU', items=[self.ITEM]) == self.CART
        assert metadata == {'order_id': 'order_test'}

    def test_checkout_can_be_retried_after_stripe_failure(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        def raise_stripe_error(**_: object) -> None:
            msg = 'Stripe request failed'
            raise RuntimeError(msg)

        original_create = stripe.checkout.Session.create
        monkeypatch.setattr(
            stripe.checkout.Session,
            'create',
            raise_stripe_error,
        )

        with pytest.raises(RuntimeError, match='Stripe request failed'):
            client.optim_stripe_create_checkout_session(
                self.CART, mode='payment'
            )

        monkeypatch.setattr(
            stripe.checkout.Session,
            'create',
            original_create,
        )

        client.optim_stripe_create_checkout_session(self.CART, mode='payment')
        assert len(capture_stripe_checkout_create_calls) == 1

    def test_checkout_preserves_only_caller_metadata(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            self.CART,
            metadata={'order_id': 'order_test'},
            mode='payment',
        )
        metadata = capture_stripe_checkout_create_calls[0]['metadata']
        assert metadata == {'order_id': 'order_test'}

    def test_returns_created_checkout_session(
        self,
        client: Client,
        fetches: list[tuple[str, str]],
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        session = client.optim_stripe_create_checkout_session(
            self.CART, mode='payment'
        )
        assert session['id'] == 'cs_test_123'
        assert len(capture_stripe_checkout_create_calls) == 1


class TestCheckoutModels:
    def test_item_rejects_invalid_values(self) -> None:
        with pytest.raises(ValidationError):
            CheckoutItem(
                stripe_product_id='p', fairx_product_id='f', quantity=0
            )
        with pytest.raises(ValidationError):
            CheckoutItem(stripe_product_id='', fairx_product_id='f')
        with pytest.raises(ValidationError):
            CheckoutItem(stripe_product_id='p', fairx_product_id='')

    def test_cart_normalizes_country_code(self) -> None:
        item = CheckoutItem(stripe_product_id='p', fairx_product_id='f')
        assert CheckoutCart(country_code='de', items=[item]).country_code == (
            'DEU'
        )

    def test_cart_rejects_unknown_country(self) -> None:
        item = CheckoutItem(stripe_product_id='p', fairx_product_id='f')
        with pytest.raises(ValidationError, match='Unknown country code'):
            CheckoutCart(country_code='ZZ', items=[item])

    def test_cart_rejects_empty_items(self) -> None:
        with pytest.raises(ValidationError):
            CheckoutCart(country_code='DEU', items=[])

    def test_cart_enforces_stripe_line_item_limit(self) -> None:
        def item(number: int) -> CheckoutItem:
            return CheckoutItem(
                stripe_product_id=f'prod_{number}', fairx_product_id='f'
            )

        CheckoutCart(country_code='DEU', items=[item(n) for n in range(100)])
        with pytest.raises(ValidationError):
            CheckoutCart(
                country_code='DEU', items=[item(n) for n in range(101)]
            )

    def test_cart_is_immutable(self) -> None:
        item = CheckoutItem(stripe_product_id='p', fairx_product_id='f')
        cart = CheckoutCart(country_code='DEU', items=[item])
        with pytest.raises(ValidationError):
            cart.country_code = 'USA'
        with pytest.raises(ValidationError):
            item.quantity = 5

    def test_mapping_rejects_empty_ids(self) -> None:
        with pytest.raises(ValidationError):
            ProductMapping(stripe_to_fairx={'': 'f'})
        with pytest.raises(ValidationError):
            ProductMapping(stripe_to_fairx={'p': ''})

    def test_mapping_is_read_only(self) -> None:
        source = {'prod_a': 'f1'}
        mapping = ProductMapping(stripe_to_fairx=source)
        assert mapping.model_dump(warnings='error') == {
            'stripe_to_fairx': {'prod_a': 'f1'}
        }
        restored = ProductMapping.model_validate_json(
            mapping.model_dump_json()
        )
        assert restored == mapping
        source['prod_b'] = 'f2'
        assert dict(mapping.stripe_to_fairx) == {'prod_a': 'f1'}
        with pytest.raises(TypeError):
            mapping.stripe_to_fairx['prod_b'] = 'f2'  # type: ignore[index]


class TestBuildCheckoutCart:
    MAPPING = ProductMapping(
        stripe_to_fairx={'prod_a': 'fairx_a', 'prod_b': 'fairx_b'}
    )

    def test_repeated_ids_become_quantity_in_first_seen_order(self) -> None:
        cart = build_checkout_cart(
            'us', ['prod_b', 'prod_a', 'prod_b'], self.MAPPING
        )
        assert cart == CheckoutCart(
            country_code='USA',
            items=[
                CheckoutItem(
                    stripe_product_id='prod_b',
                    fairx_product_id='fairx_b',
                    quantity=2,
                ),
                CheckoutItem(
                    stripe_product_id='prod_a', fairx_product_id='fairx_a'
                ),
            ],
        )

    def test_unmapped_product_is_rejected(self) -> None:
        with pytest.raises(
            exceptions.OptimInvalidCheckoutError, match='prod_missing'
        ):
            build_checkout_cart(
                'DEU', ['prod_a', 'prod_missing'], self.MAPPING
            )

    def test_bare_string_is_rejected(self) -> None:
        with pytest.raises(exceptions.OptimInvalidCheckoutError):
            build_checkout_cart('DEU', 'prod_a', self.MAPPING)

    def test_empty_list_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            build_checkout_cart('DEU', [], self.MAPPING)

    def test_unknown_country_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            build_checkout_cart('ZZ', ['prod_a'], self.MAPPING)


# ---------------------------------------------------------------------------
# Stripe: product registration
# ---------------------------------------------------------------------------


class TestOptimOnboarding:
    def test_registers_only_merchant_catalogue_fields(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        stripe_api = MagicMock()
        stripe_api.v1.products.retrieve.return_value = object()
        monkeypatch.setattr(
            stripe, 'StripeClient', lambda *a, **kw: stripe_api
        )
        create = MagicMock()
        monkeypatch.setattr(client, 'optim_create_product', create)

        client.optim_create_product_from_stripe(
            'prod_test', 'SaaS', product_name='Merchant catalogue name'
        )
        stripe_api.v1.products.retrieve.assert_called_once_with('prod_test')
        create.assert_called_once_with('Merchant catalogue name', 'SaaS')

    def test_failed_stripe_lookup_does_not_register_product(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        stripe_api = MagicMock()
        stripe_api.v1.products.retrieve.side_effect = stripe.PermissionError(
            'Account cannot read the product'
        )
        monkeypatch.setattr(
            stripe, 'StripeClient', lambda *a, **kw: stripe_api
        )
        create = MagicMock()
        monkeypatch.setattr(client, 'optim_create_product', create)
        with pytest.raises(stripe.PermissionError):
            client.optim_create_product_from_stripe(
                'prod_test', 'SaaS', product_name='Merchant catalogue name'
            )
        create.assert_not_called()
