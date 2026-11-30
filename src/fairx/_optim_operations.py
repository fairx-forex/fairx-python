"""Core operations for the FairX Optim API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from fairx import optim

if TYPE_CHECKING:
    from datetime import datetime

    from fairx.client import Client
    from fairx.models import (
        HistoricalPricePoint,
        OptimPage,
        OptimPricePublication,
        OptimProduct,
        PriceRecommendation,
    )


class OptimOperations:
    """Manage products, historical prices, and recommendations with FairX."""

    def __init__(self, client: Client) -> None:
        """Use the parent client's authenticated session."""
        self._client = client

    def create_product(
        self,
        product_name: str,
        product_category: str,
    ) -> OptimProduct:
        """Create a product for FairX price optimization."""
        return optim.create_product(
            self._client, product_name, product_category
        )

    def list_products_page(  # noqa: PLR0913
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
    ) -> OptimPage[OptimProduct]:
        """Fetch one page of products with its pagination metadata."""
        return optim.list_products_page(
            self._client,
            page=page,
            per_page=per_page,
            product_category=product_category,
            search=search,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def list_products(  # noqa: PLR0913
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
            self._client,
            page=page,
            per_page=per_page,
            product_category=product_category,
            search=search,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def get_product(self, product_id: str) -> OptimProduct:
        """Retrieve an Optim product by its FairX product ID."""
        return optim.get_product(self._client, product_id)

    def update_product(
        self,
        product_id: str,
        *,
        product_name: str | None = None,
        product_category: str | None = None,
    ) -> OptimProduct:
        """Update the provided fields of an Optim product."""
        return optim.update_product(
            self._client,
            product_id,
            product_name=product_name,
            product_category=product_category,
        )

    def delete_product(self, product_id: str) -> None:
        """Delete an Optim product by its FairX product ID."""
        optim.delete_product(self._client, product_id)

    def create_historical_price(  # noqa: PLR0913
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
            self._client,
            product_id,
            price,
            country_code,
            start_date=start_date,
            percent_assigned_variant=percent_assigned_variant,
            impression_count=impression_count,
            sales_count=sales_count,
        )

    def list_historical_prices_page(  # noqa: PLR0913
        self,
        product_id: str,
        *,
        page: int = 1,
        per_page: int = 20,
        country_code: str | None = None,
        order_by: Literal['start_date', 'updated_at', 'price'] | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> OptimPage[HistoricalPricePoint]:
        """Fetch one page of historical prices with its pagination metadata."""
        return optim.list_historical_prices_page(
            self._client,
            product_id,
            page=page,
            per_page=per_page,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def list_historical_prices(  # noqa: PLR0913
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
            self._client,
            product_id,
            page=page,
            per_page=per_page,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def get_historical_price(
        self, product_id: str, price_id: str
    ) -> HistoricalPricePoint:
        """Retrieve an Optim historical price record."""
        return optim.get_historical_price(self._client, product_id, price_id)

    def update_historical_price(  # noqa: PLR0913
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
            self._client,
            product_id,
            price_id,
            price=price,
            country_code=country_code,
            impression_count=impression_count,
            sales_count=sales_count,
            start_date=start_date,
            percent_assigned_variant=percent_assigned_variant,
        )

    def delete_historical_price(self, product_id: str, price_id: str) -> None:
        """Delete an Optim historical price record."""
        optim.delete_historical_price(self._client, product_id, price_id)

    def list_recommendations_page(  # noqa: PLR0913
        self,
        product_id: str,
        *,
        page: int = 1,
        per_page: int = 20,
        country_code: str | None = None,
        order_by: Literal['updated_at', 'country_code', 'price_recommendation']
        | None = None,
        order_by_direction: Literal['asc', 'desc'] = 'desc',
    ) -> OptimPage[PriceRecommendation]:
        """Fetch one page of recommendations with its pagination metadata."""
        return optim.list_recommendations_page(
            self._client,
            product_id,
            page=page,
            per_page=per_page,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def get_recommendations(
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
            self._client,
            product_id,
            country_code=country_code,
            order_by=order_by,
            order_by_direction=order_by_direction,
        )

    def get_recommendation(
        self, product_id: str, country_code: str
    ) -> PriceRecommendation:
        """Retrieve a country-specific FairX price recommendation."""
        return optim.get_recommendation(self._client, product_id, country_code)

    def get_recommendations_for_countries(
        self,
        product_id: str,
        country_codes: list[str],
    ) -> dict[str, PriceRecommendation]:
        """Retrieve the current recommendation for each country code."""
        return optim.get_recommendations_for_countries(
            self._client, product_id, country_codes
        )

    def record_published_prices(
        self, publication: OptimPricePublication
    ) -> list[HistoricalPricePoint]:
        """Reconcile a saved publication with FairX history."""
        return optim.record_published_prices(self._client, publication)
