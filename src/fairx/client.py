"""FairX API Client"""

from __future__ import annotations

from importlib.util import find_spec
from typing import TYPE_CHECKING, Literal
from warnings import warn

from niquests import HTTPError, Session as NiquestsSession

from fairx import exceptions, optim
from fairx.config import Settings
from fairx.models import (
    CheckoutCart,
    ConvertErrorResponse,
    ConvertResponse,
    CurrencyResolutionStrategy,
    HistoricalPricePoint,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
    SameCurrencyPolicy,
    StripeCurrencyOptionCandidate,
)

HTTP_STATUS_UNAUTHORIZED = 401
HTTP_STATUS_PAYMENT_REQUIRED = 402
HTTP_STATUS_NOT_FOUND = 404
HTTP_STATUS_TOO_MANY_REQUESTS = 429
HTTP_STATUS_UNPROCESSABLE_ENTITY = 422
_has_stripe = find_spec('stripe') is not None

if _has_stripe:
    from fairx import stripe as fairx_stripe

if TYPE_CHECKING:
    import sys

    from datetime import datetime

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

    optim_list_products_page = optim.list_products_page
    optim_list_historical_prices_page = optim.list_historical_prices_page
    optim_list_recommendations_page = optim.list_recommendations_page

    def optim_create_product(
        self,
        product_name: str,
        product_category: str,
    ) -> OptimProduct:
        """Create a product for FairX price optimization."""
        return optim.create_product(self, product_name, product_category)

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
        return optim.list_products(
            self,
            page=page,
            per_page=per_page,
            product_category=product_category,
            search=search,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def optim_get_product(self, product_id: str) -> OptimProduct:
        """Retrieve an Optim product by its FairX product ID."""
        return optim.get_product(self, product_id)

    def optim_update_product(
        self,
        product_id: str,
        *,
        product_name: str | None = None,
        product_category: str | None = None,
    ) -> OptimProduct:
        """Update the provided fields of an Optim product."""
        return optim.update_product(
            self,
            product_id,
            product_name=product_name,
            product_category=product_category,
        )

    def optim_delete_product(self, product_id: str) -> None:
        """Delete an Optim product by its FairX product ID."""
        optim.delete_product(self, product_id)

    def optim_create_historical_price(  # noqa: PLR0913
        self,
        product_id: str,
        price: float,
        country_code: str,
        start_date: str | datetime,
        percent_assigned_variant: float,
        *,
        impression_count: int | None = None,
        sales_count: int | None = None,
    ) -> HistoricalPricePoint:
        """Create a price record; omit counts unless they are known."""
        return optim.create_historical_price(
            self,
            product_id,
            price,
            country_code,
            start_date=start_date,
            percent_assigned_variant=percent_assigned_variant,
            impression_count=impression_count,
            sales_count=sales_count,
        )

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
        return optim.list_historical_prices(
            self,
            product_id,
            page=page,
            per_page=per_page,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def optim_get_historical_price(
        self, product_id: str, price_id: str
    ) -> HistoricalPricePoint:
        """Retrieve an Optim historical price record."""
        return optim.get_historical_price(self, product_id, price_id)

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
        return optim.update_historical_price(
            self,
            product_id,
            price_id,
            price=price,
            country_code=country_code,
            impression_count=impression_count,
            sales_count=sales_count,
            start_date=start_date,
            percent_assigned_variant=percent_assigned_variant,
        )

    def optim_delete_historical_price(
        self, product_id: str, price_id: str
    ) -> None:
        """Delete an Optim historical price record."""
        optim.delete_historical_price(self, product_id, price_id)

    def optim_get_recommendations(
        self,
        product_id: str,
        *,
        country_code: str | None = None,
        order_by: Literal['updated_at', 'country_code', 'price_recommendation']
        | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> list[PriceRecommendation]:
        """List FairX price recommendations for an Optim product."""
        return optim.get_recommendations(
            self,
            product_id,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def optim_get_recommendation(
        self, product_id: str, country_code: str
    ) -> PriceRecommendation:
        """Retrieve a country-specific FairX price recommendation."""
        return optim.get_recommendation(self, product_id, country_code)

    def optim_get_recommendations_for_countries(
        self,
        product_id: str,
        country_codes: list[str],
    ) -> dict[str, PriceRecommendation]:
        """Retrieve the current recommendation for each country code."""
        return optim.get_recommendations_for_countries(
            self, product_id, country_codes
        )

    def optim_record_published_prices(
        self, publication: OptimPricePublication
    ) -> list[HistoricalPricePoint]:
        """Reconcile a saved publication with FairX history."""
        return optim.record_published_prices(self, publication)

    if _has_stripe:

        def stripe_create_checkout_session(
            self,
            source_country: str,
            transaction_country: str,
            *,
            add_metadata: bool = False,
            **kwargs: Unpack[fairx_stripe.CheckoutCreateParams],
        ) -> stripe.checkout.Session:
            """Create a Convert-priced Checkout Session and return it."""
            return fairx_stripe.create_checkout_session(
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

        def optim_preview_stripe_prices(
            self,
            recommendations: list[PriceRecommendation],
        ) -> list[StripeCurrencyOptionCandidate]:
            """Resolve caller-held recommendations into Stripe candidates."""
            return optim.preview_stripe_prices(recommendations)

        def optim_publish_stripe_prices(
            self,
            stripe_price_id: str,
            approved_candidates: list[StripeCurrencyOptionCandidate],
            *,
            percent_assigned_variant: float = 100.0,
        ) -> OptimPricePublication:
            """Update Stripe and return a receipt for the FairX history job."""
            return optim.publish_stripe_prices(
                self,
                stripe_price_id,
                approved_candidates,
                percent_assigned_variant=percent_assigned_variant,
            )

        def optim_apply_stripe_prices(
            self,
            stripe_price_id: str,
            approved_candidates: list[StripeCurrencyOptionCandidate],
            *,
            percent_assigned_variant: float = 100.0,
        ) -> list[HistoricalPricePoint]:
            """Apply approved Stripe prices, then record them in FairX."""
            return optim.apply_stripe_prices(
                client=self,
                stripe_price_id=stripe_price_id,
                approved_candidates=approved_candidates,
                percent_assigned_variant=percent_assigned_variant,
            )

        def optim_stripe_create_checkout_session(
            self,
            cart: CheckoutCart,
            **kwargs: Unpack[fairx_stripe.CheckoutCreateParams],
        ) -> stripe.checkout.Session:
            """Create a Stripe checkout session priced by FairX."""
            return optim.stripe_create_checkout_session(
                client=self,
                cart=cart,
                **kwargs,
            )

        def optim_create_product_from_stripe(
            self,
            stripe_product_id: str,
            product_category: str,
            *,
            product_name: str,
        ) -> OptimProduct:
            """Register a verified Stripe product with your catalogue name."""
            return optim.create_product_from_stripe(
                client=self,
                stripe_product_id=stripe_product_id,
                product_category=product_category,
                product_name=product_name,
            )
