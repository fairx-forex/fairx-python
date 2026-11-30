"""FairX API Client"""

from __future__ import annotations

from math import isfinite
from typing import TYPE_CHECKING, Literal
from warnings import warn

from niquests import Session as NiquestsSession

from fairx import exceptions, optim, stripe as fairx_stripe
from fairx._http import check_convert_response
from fairx._stripe_operations import StripeOperations
from fairx.config import Settings
from fairx.models import (
    ConvertResponse,
    HistoricalPricePoint,
    OptimPricePublication,
    OptimProduct,
    PriceRecommendation,
)

MAX_CONVERT_AMOUNT = 10**12

if TYPE_CHECKING:
    from datetime import datetime

    from pydantic.types import PositiveFloat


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
            settings_bundle['stripe_api_key'] = stripe_api_key

        self.settings = Settings.model_validate(settings_bundle)

        stripe_issue = fairx_stripe.dependency_issue
        if self.settings.stripe_api_key and stripe_issue:
            warn(
                f"{stripe_issue}. Install 'fairx[stripe]' to use the "
                'configured Stripe API key.',
                category=RuntimeWarning,
                stacklevel=2,
            )
        elif (
            not self.settings.stripe_api_key
            and fairx_stripe.dependency_issue is None
        ):
            warn(
                'Stripe API key not provided but package is installed',
                category=ImportWarning,
                stacklevel=2,
            )

        if stripe_issue is None:
            self.stripe = StripeOperations(self)

        self.http_client = NiquestsSession(
            base_url=str(self.settings.fairx_url),
            headers={'fairx-api-key': self.settings.fairx_api_key},
        )

    def convert(
        self,
        source_country: str,
        target_country: str,
        amount: PositiveFloat,
    ) -> ConvertResponse:
        """Convert currency from source to target country"""
        if amount <= 0:
            msg = 'Amount must be positive'
            raise exceptions.InvalidAmountError(msg)
        if (
            isinstance(amount, bool)
            or amount > MAX_CONVERT_AMOUNT
            or not isfinite(amount)
        ):
            msg = 'Amount must be finite and at most 10^12 source major units'
            raise exceptions.InvalidAmountError(msg)
        response = self.http_client.get(
            f'/v1/convert/{source_country}/{amount}/{target_country}',
        )
        check_convert_response(response)
        return ConvertResponse.model_validate(response.json())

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
