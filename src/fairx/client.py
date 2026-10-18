"""FairX API Client"""

from __future__ import annotations

from datetime import datetime, timezone
from importlib.util import find_spec
from math import isfinite
from typing import TYPE_CHECKING, Literal, NoReturn
from warnings import warn

from niquests import HTTPError
from niquests import Session as NiquestsSession

from fairx import exceptions
from fairx.config import Settings
from fairx.models import (
    ConvertErrorResponse,
    ConvertResponse,
    CurrencyResolutionStrategy,
    HistoricalPricePoint,
    OptimProduct,
    PriceRecommendation,
    SameCurrencyPolicy,
    StripePricePreview,
)

HTTP_STATUS_UNAUTHORIZED = 401
HTTP_STATUS_PAYMENT_REQUIRED = 402
HTTP_STATUS_NOT_FOUND = 404
HTTP_STATUS_TOO_MANY_REQUESTS = 429
HTTP_STATUS_UNPROCESSABLE_ENTITY = 422
OPTIM_MAX_PER_PAGE = 100
OPTIM_MIN_PERCENT_ASSIGNED_VARIANT = 0.0
OPTIM_MAX_PERCENT_ASSIGNED_VARIANT = 100.0

_has_stripe = find_spec('stripe') is not None

if _has_stripe:
    from fairx import optim
    from fairx import stripe as fairx_stripe

if TYPE_CHECKING:
    import sys

    import stripe

    from pydantic.types import PositiveFloat

    if sys.version_info >= (3, 11):
        from typing import Unpack
    else:
        from typing_extensions import Unpack


class Client:
    """FairX API Client"""

    settings: Settings
    http_client: NiquestsSession

    def __init__(
        self,
        api_key: str | None = None,
        stripe_api_key: str | None = None,
    ) -> None:
        """Prepare HTTP client and settings"""
        settings_bundle: dict[str, str] = {}
        if api_key:
            settings_bundle['fairx_api_key'] = api_key
        if stripe_api_key:
            if not _has_stripe:
                warn(
                    ImportWarning(
                        'Stripe API key provided but package is not installed'
                    ),
                    category=ImportWarning,
                    stacklevel=2,
                )
            settings_bundle['stripe_api_key'] = stripe_api_key

        self.settings = Settings.model_validate(settings_bundle)

        if not self.settings.stripe_api_key and _has_stripe:
            warn(
                'Stripe API key not provided but package is installed',
                category=ImportWarning,
                stacklevel=2,
            )

        self.http_client = NiquestsSession(
            base_url=str(self.settings.fairx_url),
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )

    def convert(  # noqa: C901
        self,
        source_country: str,
        target_country: str,
        amount: PositiveFloat,
    ) -> ConvertResponse:
        """Convert currency from source to target country"""
        if amount <= 0:
            msg = 'Amount must be positive'
            raise exceptions.InvalidAmountError(msg)
        response = self.http_client.get(
            f'/v1/convert/{source_country}/{amount}/{target_country}',
        )
        try:
            response.raise_for_status()
            return ConvertResponse.model_validate(response.json())
        except HTTPError as e:
            if e.response is None:
                raise
            error_response = ConvertErrorResponse.model_validate(
                e.response.json()
            )
            status = e.response.status_code

            if status == HTTP_STATUS_UNAUTHORIZED:
                if error_response.error == 'Missing API key':
                    raise exceptions.MissingApiKeyError from e
                if error_response.error == 'Invalid API key':
                    raise exceptions.InvalidApiKeyError from e
            if status == HTTP_STATUS_PAYMENT_REQUIRED:
                raise exceptions.ExpiredApiKeyError from e
            if status == HTTP_STATUS_TOO_MANY_REQUESTS:
                raise exceptions.RateLimitExceededError from e
            if status == HTTP_STATUS_UNPROCESSABLE_ENTITY:
                raise exceptions.InvalidAmountError from e
            if status == HTTP_STATUS_NOT_FOUND:
                if error_response.error == 'Source country not found':
                    raise exceptions.InvalidSourceCountryError from e
                if error_response.error == 'Target country not found':
                    raise exceptions.InvalidTargetCountryError from e

            raise

    def _raise_for_optim_http_error(self, e: HTTPError, path: str) -> NoReturn:
        # maps optim endpoint HTTP errors to typed SDK exceptions
        if e.response is None:
            raise e
        status = e.response.status_code
        if status == HTTP_STATUS_UNAUTHORIZED:
            body = e.response.json()
            if body.get('error') == 'Missing API key':
                raise exceptions.MissingApiKeyError from e
            raise exceptions.InvalidApiKeyError from e
        if status == HTTP_STATUS_PAYMENT_REQUIRED:
            raise exceptions.ExpiredApiKeyError from e
        if status == HTTP_STATUS_TOO_MANY_REQUESTS:
            raise exceptions.RateLimitExceededError from e
        if status == HTTP_STATUS_NOT_FOUND:
            if '/historical-prices/' in path:
                raise exceptions.OptimHistoricalPriceNotFoundError from e
            if '/recommendations/' in path:
                raise exceptions.OptimRecommendationNotFoundError from e
            raise exceptions.OptimProductNotFoundError from e
        raise e

    @staticmethod
    def _validate_optim_pagination(page: int, per_page: int) -> None:
        if page < 1:
            msg = f'page must be at least 1; got {page}'
            raise exceptions.OptimInvalidPaginationError(msg)
        if per_page < 1 or per_page > OPTIM_MAX_PER_PAGE:
            msg = (
                f'per_page must be between 1 and {OPTIM_MAX_PER_PAGE}; '
                f'got {per_page}'
            )
            raise exceptions.OptimInvalidPaginationError(msg)

    @staticmethod
    def _validate_optim_non_negative(
        field_name: str,
        value: float,
        *,
        error_type: type[
            exceptions.OptimInvalidPriceError
            | exceptions.OptimInvalidCountError
        ],
    ) -> None:
        if not isfinite(value) or value < 0:
            msg = (
                f'{field_name} must be greater than or equal to 0; got {value}'
            )
            raise error_type(msg)

    @staticmethod
    def _validate_optim_percent_assigned_variant(value: float) -> None:
        if (
            not isfinite(value)
            or value < OPTIM_MIN_PERCENT_ASSIGNED_VARIANT
            or value > OPTIM_MAX_PERCENT_ASSIGNED_VARIANT
        ):
            msg = (
                'percent_assigned_variant must be between '
                f'{OPTIM_MIN_PERCENT_ASSIGNED_VARIANT:.0f} and '
                f'{OPTIM_MAX_PERCENT_ASSIGNED_VARIANT:.0f};'
                f' got {value}'
            )
            raise exceptions.OptimInvalidPercentAssignedVariantError(msg)

    @staticmethod
    def _normalize_optim_timestamp(
        value: str | datetime,
        *,
        field_name: str,
    ) -> str:
        parsed: datetime
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            except ValueError as exc:
                msg = (
                    f'{field_name} must be a valid ISO 8601 datetime string '
                    f'or datetime object; got {value!r}'
                )
                raise exceptions.OptimInvalidTimestampError(msg) from exc
        else:
            parsed = value

        if parsed.tzinfo is None:
            msg = (
                f'{field_name} must include timezone information;'
                f' got {value!r}'
            )
            raise exceptions.OptimInvalidTimestampError(msg)

        return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')

    def optim_create_product(
        self,
        product_name: str,
        product_category: str,
    ) -> OptimProduct:
        """Create a product for FairX price optimization."""
        path = '/v1/optim/products'
        response = self.http_client.post(
            path,
            json={
                'product_name': product_name,
                'product_category': product_category,
            },
        )
        try:
            response.raise_for_status()
            return OptimProduct.model_validate(response.json()['result'])
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_list_products(  # noqa: PLR0913
        self,
        *,
        page: int = 1,
        per_page: int = 20,
        product_category: str | None = None,
        search: str | None = None,
        order_by: Literal[
            'product_name', 'product_category', 'created_at', 'updated_at'
        ]
        | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> list[OptimProduct]:
        """List Optim products with optional filters and ordering."""
        self._validate_optim_pagination(page, per_page)
        path = '/v1/optim/products'
        params: dict[str, str] = {
            'page': str(page),
            'per_page': str(per_page),
        }
        if product_category is not None:
            params['product_category'] = product_category
        if search is not None:
            params['search'] = search
        if order_by is not None:
            params['order_by'] = order_by
            params['order_by_direction'] = order_by_direction
        response = self.http_client.get(path, params=params)
        try:
            response.raise_for_status()
            return [
                OptimProduct.model_validate(r)
                for r in response.json()['result']
            ]
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_get_product(self, product_id: str) -> OptimProduct:
        """Retrieve an Optim product by its FairX product ID."""
        path = f'/v1/optim/products/{product_id}'
        response = self.http_client.get(path)
        try:
            response.raise_for_status()
            return OptimProduct.model_validate(response.json()['result'])
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_update_product(
        self,
        product_id: str,
        *,
        product_name: str | None = None,
        product_category: str | None = None,
    ) -> OptimProduct:
        """Update the provided fields of an Optim product."""
        path = f'/v1/optim/products/{product_id}'
        body: dict[str, str] = {}
        if product_name is not None:
            body['product_name'] = product_name
        if product_category is not None:
            body['product_category'] = product_category
        response = self.http_client.put(path, json=body)
        try:
            response.raise_for_status()
            return OptimProduct.model_validate(response.json()['result'])
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_delete_product(self, product_id: str) -> None:
        """Delete an Optim product by its FairX product ID."""
        path = f'/v1/optim/products/{product_id}'
        response = self.http_client.delete(path)
        try:
            response.raise_for_status()
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_create_historical_price(  # noqa: PLR0913
        self,
        product_id: str,
        price: float,
        country_code: str,
        start_date: str | datetime,
        percent_assigned_variant: float,
        *,
        impression_count: int = 0,
        sales_count: int = 0,
    ) -> HistoricalPricePoint:
        """Create an observed price record for an Optim product."""
        self._validate_optim_non_negative(
            'price', price, error_type=exceptions.OptimInvalidPriceError
        )
        self._validate_optim_non_negative(
            'impression_count',
            impression_count,
            error_type=exceptions.OptimInvalidCountError,
        )
        self._validate_optim_non_negative(
            'sales_count',
            sales_count,
            error_type=exceptions.OptimInvalidCountError,
        )
        self._validate_optim_percent_assigned_variant(percent_assigned_variant)
        path = f'/v1/optim/products/{product_id}/historical-prices'
        start_date_value = self._normalize_optim_timestamp(
            start_date, field_name='start_date'
        )
        response = self.http_client.post(
            path,
            json={
                'price': price,
                'country_code': country_code,
                'start_date': start_date_value,
                'percent_assigned_variant': percent_assigned_variant,
                'impression_count': impression_count,
                'sales_count': sales_count,
            },
        )
        try:
            response.raise_for_status()
            return HistoricalPricePoint.model_validate(
                response.json()['result']
            )
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_list_historical_prices(  # noqa: PLR0913
        self,
        product_id: str,
        *,
        page: int = 1,
        per_page: int = 20,
        country_code: str | None = None,
        order_by: Literal['start_date', 'updated_at', 'price'] | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> list[HistoricalPricePoint]:
        """List historical price records for an Optim product."""
        self._validate_optim_pagination(page, per_page)
        path = f'/v1/optim/products/{product_id}/historical-prices'
        params: dict[str, str] = {
            'page': str(page),
            'per_page': str(per_page),
        }
        if country_code is not None:
            params['country_code'] = country_code
        if order_by is not None:
            params['order_by'] = order_by
            params['order_by_direction'] = order_by_direction
        response = self.http_client.get(path, params=params)
        try:
            response.raise_for_status()
            return [
                HistoricalPricePoint.model_validate(r)
                for r in response.json()['result']
            ]
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_get_historical_price(
        self, product_id: str, price_id: str
    ) -> HistoricalPricePoint:
        """Retrieve an Optim historical price record."""
        path = f'/v1/optim/products/{product_id}/historical-prices/{price_id}'
        response = self.http_client.get(path)
        try:
            response.raise_for_status()
            return HistoricalPricePoint.model_validate(
                response.json()['result']
            )
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_update_historical_price(  # noqa: PLR0913
        self,
        product_id: str,
        price_id: str,
        *,
        price: float | None = None,
        country_code: str | None = None,
        impression_count: int | None = None,
        sales_count: int | None = None,
        start_date: str | datetime | None = None,
        percent_assigned_variant: float | None = None,
    ) -> HistoricalPricePoint:
        """Update fields on an Optim historical price record."""
        path = f'/v1/optim/products/{product_id}/historical-prices/{price_id}'
        body: dict[str, object] = {}
        if price is not None:
            self._validate_optim_non_negative(
                'price', price, error_type=exceptions.OptimInvalidPriceError
            )
            body['price'] = price
        if country_code is not None:
            body['country_code'] = country_code
        if impression_count is not None:
            self._validate_optim_non_negative(
                'impression_count',
                impression_count,
                error_type=exceptions.OptimInvalidCountError,
            )
            body['impression_count'] = impression_count
        if sales_count is not None:
            self._validate_optim_non_negative(
                'sales_count',
                sales_count,
                error_type=exceptions.OptimInvalidCountError,
            )
            body['sales_count'] = sales_count
        if start_date is not None:
            body['start_date'] = self._normalize_optim_timestamp(
                start_date, field_name='start_date'
            )
        if percent_assigned_variant is not None:
            self._validate_optim_percent_assigned_variant(
                percent_assigned_variant
            )
            body['percent_assigned_variant'] = percent_assigned_variant
        response = self.http_client.put(path, json=body)
        try:
            response.raise_for_status()
            return HistoricalPricePoint.model_validate(
                response.json()['result']
            )
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_delete_historical_price(
        self, product_id: str, price_id: str
    ) -> None:
        """Delete an Optim historical price record."""
        path = f'/v1/optim/products/{product_id}/historical-prices/{price_id}'
        response = self.http_client.delete(path)
        try:
            response.raise_for_status()
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_get_recommendations(  # noqa: PLR0913
        self,
        product_id: str,
        *,
        page: int = 1,
        per_page: int = 20,
        country_code: str | None = None,
        order_by: Literal['updated_at', 'country_code', 'price_recommendation']
        | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> list[PriceRecommendation]:
        """List FairX price recommendations for an Optim product."""
        self._validate_optim_pagination(page, per_page)
        path = f'/v1/optim/products/{product_id}/recommendations'
        params: dict[str, str] = {
            'page': str(page),
            'per_page': str(per_page),
        }
        if country_code is not None:
            params['country_code'] = country_code
        if order_by is not None:
            params['order_by'] = order_by
            params['order_by_direction'] = order_by_direction
        response = self.http_client.get(path, params=params)
        try:
            response.raise_for_status()
            return [
                PriceRecommendation.model_validate(r)
                for r in response.json()['result']
            ]
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    def optim_get_recommendation(
        self, product_id: str, country_code: str
    ) -> PriceRecommendation:
        """Retrieve a country-specific FairX price recommendation."""
        path = (
            f'/v1/optim/products/{product_id}/recommendations/{country_code}'
        )
        response = self.http_client.get(path)
        try:
            response.raise_for_status()
            return PriceRecommendation.model_validate(
                response.json()['result']
            )
        except HTTPError as e:
            self._raise_for_optim_http_error(e, path)

    if _has_stripe:

        def stripe_create_checkout_session(
            self,
            source_country: str,
            transaction_country: str,
            *,
            add_metadata: bool = False,
            **kwargs: Unpack[fairx_stripe.CheckoutCreateParams],
        ) -> None:
            """Self wrapper for stripe create_checkout_session"""
            fairx_stripe.create_checkout_session(
                client=self,
                source_country=source_country,
                transaction_country=transaction_country,
                add_metadata=add_metadata,
                **kwargs,
            )

        def stripe_update_multicurrency_prices(  # noqa: PLR0913
            self,
            price_id: str,
            new_amount: float,
            source_country: str,
            target_countries: set[str],
            currency_resolution_strategy: CurrencyResolutionStrategy = 'population_weighted_mean',  # noqa: E501
            same_currency_policy: SameCurrencyPolicy = 'preserve_source',
        ) -> None:
            """Self wrapper for stripe update"""
            fairx_stripe.update_multicurrency_prices(
                client=self,
                price_id=price_id,
                new_amount=new_amount,
                source_country=source_country,
                target_countries=target_countries,
                currency_resolution_strategy=currency_resolution_strategy,
                same_currency_policy=same_currency_policy,
            )

        def optim_preview_fairx_price_reco_for_stripe(
            self,
            product_id: str,
            *,
            page: int = 1,
            per_page: int = 20,
            country_code: str | None = None,
        ) -> list[StripePricePreview]:
            """Format FairX Optim recommendations for Stripe locally."""
            return optim.preview_fairx_price_reco_for_stripe(
                client=self,
                product_id=product_id,
                page=page,
                per_page=per_page,
                country_code=country_code,
            )

        def optim_apply_stripe_prices(
            self,
            product_id: str,
            stripe_price_id: str,
            *,
            page: int = 1,
            per_page: int = 20,
            country_code: str | None = None,
        ) -> None:
            """Apply FairX recommendations to a Stripe catalog price."""
            optim.apply_stripe_prices(
                client=self,
                product_id=product_id,
                stripe_price_id=stripe_price_id,
                page=page,
                per_page=per_page,
                country_code=country_code,
            )

        def optim_stripe_create_checkout_session(
            self,
            product_id: str,
            transaction_country: str,
            *,
            add_metadata: bool = False,
            **kwargs: Unpack[fairx_stripe.CheckoutCreateParams],
        ) -> stripe.checkout.Session:
            """Create a FairX-priced Stripe checkout session."""
            return optim.stripe_create_checkout_session(
                client=self,
                product_id=product_id,
                transaction_country=transaction_country,
                add_metadata=add_metadata,
                **kwargs,
            )

        def optim_create_product_from_stripe(
            self,
            stripe_product_id: str,
            product_category: str,
            *,
            product_name: str | None = None,
        ) -> OptimProduct:
            """Create an Optim product from a Stripe product."""
            return optim.create_product_from_stripe(
                client=self,
                stripe_product_id=stripe_product_id,
                product_category=product_category,
                product_name=product_name,
            )

        def optim_sync_stripe_prices(
            self,
            product_id: str,
            stripe_product_id: str,
            *,
            target_countries: list[str] | None = None,
            include_inactive: bool = True,
            percent_assigned_variant: float = 100.0,
        ) -> list[HistoricalPricePoint]:
            """Import Stripe price history into FairX Optim."""
            return optim.sync_stripe_prices(
                client=self,
                product_id=product_id,
                stripe_product_id=stripe_product_id,
                target_countries=target_countries,
                include_inactive=include_inactive,
                percent_assigned_variant=percent_assigned_variant,
            )
