"""Tests for FairX Optim API — products, historical prices, recommendations,
Stripe price optimization, checkout, and onboarding helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import MagicMock

import niquests_mock as niquests_mock_module
import pytest
import stripe

from fairx import Client, exceptions, optim
from fairx.country_data import COUNTRY_DATA, countries_for_currency
from fairx.models import (
    HistoricalPricePoint,
    OptimProduct,
    PriceRecommendation,
    StripeCurrencyOptionCandidate,
)
from fairx.stripe import format_amount_for_stripe, parse_amount_from_stripe
from tests.optim_test_fixtures import (
    BASE,
    CUSTOMER_ID,
    HISTORICAL_PRICE_DATA,
    PRICE_ID,
    PRODUCT_DATA,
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
            PRODUCT_ID, ['USA', 'DEU', 'USA']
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
            for country_code, data in COUNTRY_DATA.items()
            if data['currency'] != 'EUR'
        ][:77]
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
        candidates = client.optim_preview_stripe_prices(recommendations)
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
            f'{BASE}/v1/optim/products/x/recommendations?page=1&per_page=100'
        ).respond(json={}, status_code=404)
        with pytest.raises(exceptions.OptimProductNotFoundError):
            self.client.optim_get_recommendations('x')


# ---------------------------------------------------------------------------
# Stripe: preview prices
# ---------------------------------------------------------------------------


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

    def test_apply_skips_matching_historical_price_from_same_day(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        existing = HistoricalPricePoint.model_validate(
            {
                **HISTORICAL_PRICE_DATA,
                'country_code': 'DEU',
                'price': 25.0,
                'start_date': datetime.now(timezone.utc)
                .replace(hour=0, minute=0, second=0, microsecond=0)
                .isoformat(),
            }
        )
        list_calls: list[dict[str, object]] = []

        def list_history(
            product_id: str,
            **kwargs: object,
        ) -> list[HistoricalPricePoint]:
            list_calls.append(kwargs)
            return [existing]

        def unexpected_create(*args: object, **kwargs: object) -> None:
            pytest.fail('matching same-day history must not be created again')

        monkeypatch.setattr(
            client, 'optim_list_historical_prices', list_history
        )
        monkeypatch.setattr(
            client, 'optim_create_historical_price', unexpected_create
        )
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )

        records = client.optim_apply_stripe_prices(
            'price_test_123', candidates
        )

        assert capture_stripe_modify_calls
        assert records == [existing]
        assert list_calls == [
            {
                'page': 1,
                'per_page': 100,
                'country_code': 'DEU',
                'order_by': 'start_date',
                'order_by_direction': 'desc',
            }
        ]

    def test_apply_skips_matching_price_within_window_across_midnight(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        fixed_now = datetime(2026, 1, 2, 0, 2, tzinfo=timezone.utc)
        datetime_mock = MagicMock()
        datetime_mock.now.return_value = fixed_now
        monkeypatch.setattr(optim, 'datetime', datetime_mock)
        existing = HistoricalPricePoint.model_validate(
            {
                **HISTORICAL_PRICE_DATA,
                'country_code': 'DEU',
                'price': 25.0,
                'start_date': (fixed_now - timedelta(minutes=2)).isoformat(),
            }
        )
        monkeypatch.setattr(
            client,
            'optim_list_historical_prices',
            lambda *args, **kwargs: [existing],
        )

        def unexpected_create(*args: object, **kwargs: object) -> None:
            pytest.fail('matching recent history must not be created again')

        monkeypatch.setattr(
            client, 'optim_create_historical_price', unexpected_create
        )
        candidates = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )

        records = client.optim_apply_stripe_prices(
            'price_test_123', candidates
        )

        assert capture_stripe_modify_calls
        assert records == [existing]

    def test_apply_retry_after_partial_history_failure_skips_existing_row(
        self,
        client: Client,
        monkeypatch: pytest.MonkeyPatch,
        capture_stripe_modify_calls: list,
    ) -> None:
        history_by_country: dict[str, list[HistoricalPricePoint]] = {}
        create_calls: list[str] = []
        fail_fra_once = True

        def list_history(
            product_id: str,
            **kwargs: object,
        ) -> list[HistoricalPricePoint]:
            return history_by_country.get(str(kwargs['country_code']), [])

        def create_history(
            product_id: str,
            price: float,
            country_code: str,
            start_date: datetime | str,
            percent_assigned_variant: float,
            **kwargs: object,
        ) -> HistoricalPricePoint:
            nonlocal fail_fra_once
            create_calls.append(country_code)
            if country_code == 'FRA' and fail_fra_once:
                fail_fra_once = False
                msg = 'history write failed'
                raise RuntimeError(msg)
            point = HistoricalPricePoint.model_validate(
                {
                    **HISTORICAL_PRICE_DATA,
                    'country_code': country_code,
                    'price': price,
                    'start_date': (
                        start_date.isoformat()
                        if isinstance(start_date, datetime)
                        else start_date
                    ),
                }
            )
            history_by_country.setdefault(country_code, []).append(point)
            return point

        monkeypatch.setattr(
            client, 'optim_list_historical_prices', list_history
        )
        monkeypatch.setattr(
            client, 'optim_create_historical_price', create_history
        )
        candidates = client.optim_preview_stripe_prices(
            [
                PriceRecommendation.model_validate(RECOMMENDATION_DEU),
                PriceRecommendation.model_validate(
                    {
                        **RECOMMENDATION_DEU,
                        'country_code': 'FRA',
                        'price_recommendation': 30.0,
                    }
                ),
            ]
        )

        with pytest.raises(RuntimeError, match='history write failed'):
            client.optim_apply_stripe_prices('price_test_123', candidates)

        assert [point.country_code for point in history_by_country['DEU']] == [
            'DEU'
        ]
        records = client.optim_apply_stripe_prices(
            'price_test_123', candidates
        )

        assert [record.country_code for record in records] == ['DEU', 'FRA']
        assert create_calls == ['DEU', 'FRA', 'FRA']
        assert len(capture_stripe_modify_calls) == 2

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

    def test_apply_rejects_candidates_from_multiple_products(
        self,
        client: Client,
        capture_stripe_modify_calls: list,
    ) -> None:
        candidate = client.optim_preview_stripe_prices(
            [PriceRecommendation.model_validate(RECOMMENDATION_DEU)]
        )[0]
        other_candidate = candidate.model_copy(
            update={'currency': 'usd', 'product_id': 'another-product'}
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
    BASE_LINE_ITEMS = [
        {'price_data': {'product': 'prod_test', 'unit_amount': 100}}
    ]
    RECOMMENDATION = PriceRecommendation.model_validate(RECOMMENDATION_DEU)

    def test_raises_when_line_items_missing(self, client: Client) -> None:
        with pytest.raises(exceptions.StripeLineItemsMissingError):
            client.optim_stripe_create_checkout_session(
                self.RECOMMENDATION, 'DEU', mode='payment'
            )

    def test_raises_when_price_id_included(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
    ) -> None:
        with pytest.raises(exceptions.StripePriceTypeIncludedError):
            client.optim_stripe_create_checkout_session(
                self.RECOMMENDATION,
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
                self.RECOMMENDATION,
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
                self.RECOMMENDATION,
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
                self.RECOMMENDATION,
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
        """unit_amount is forbidden; the approved recommendation provides it."""
        with pytest.raises(exceptions.StripeUnitAmountIncludedError):
            client.optim_stripe_create_checkout_session(
                self.RECOMMENDATION,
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
            self.RECOMMENDATION,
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
            self.RECOMMENDATION,
            'DEU',
            line_items=line_items,
            metadata=metadata,
            mode='payment',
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
                self.RECOMMENDATION,
                'DEU',
                line_items=line_items,
                mode='payment',
            )

        assert line_items == [{'price_data': {'product': 'prod_test'}}]
        monkeypatch.setattr(
            stripe.checkout.Session,
            'create',
            original_create,
        )

        client.optim_stripe_create_checkout_session(
            self.RECOMMENDATION,
            'DEU',
            line_items=line_items,
            mode='payment',
        )
        assert len(capture_stripe_checkout_create_calls) == 1

    def test_checkout_preserves_only_caller_metadata(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        client.optim_stripe_create_checkout_session(
            self.RECOMMENDATION,
            'DEU',
            line_items=[{'price_data': {'product': 'prod_test'}}],
            metadata={'order_id': 'order_test'},
            mode='payment',
        )
        metadata = capture_stripe_checkout_create_calls[0]['metadata']
        assert metadata == {'order_id': 'order_test'}

    def test_returns_created_checkout_session(
        self,
        client: Client,
        mock_optim_api: niquests_mock_module.MockRouter,
        capture_stripe_checkout_create_calls: list,
    ) -> None:
        session = client.optim_stripe_create_checkout_session(
            self.RECOMMENDATION,
            'DEU',
            line_items=[{'price_data': {'product': 'prod_test'}}],
            mode='payment',
        )
        assert session['id'] == 'cs_test_123'
        assert len(capture_stripe_checkout_create_calls) == 1


# ---------------------------------------------------------------------------
# Stripe: product registration
# ---------------------------------------------------------------------------


class TestOptimOnboarding:
    @pytest.fixture(autouse=True)
    def extend_stripe_mock(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Extend FakeStripeClient with products.retrieve."""

        class FakeStripeProductsService:
            @staticmethod
            def retrieve(stripe_product_id: str) -> MagicMock:
                product = MagicMock()
                product.name = 'Stripe Product Name'
                return product

        class FakeStripeClient:
            def __init__(self, *_: object, **__: object) -> None:
                self.products = FakeStripeProductsService()

        stripe_client = FakeStripeClient()
        monkeypatch.setattr(
            stripe,
            'StripeClient',
            lambda *_, **__: stripe_client,
        )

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
