"""Models defining the shape of data"""

from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType
from typing import Generic, Literal, TypeVar

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
)
from pydantic.alias_generators import to_camel

from fairx.country_data import alpha3_country_code

# Stripe allows at most 100 line items in payment mode.
CHECKOUT_MAX_LINE_ITEMS = 100

CurrencyResolutionStrategy = Literal[
    'highest',
    'lowest',
    'median',
    'population_weighted_mean',
]

SameCurrencyPolicy = Literal[
    'preserve_source',
    'reprice_source_target_only',
    'reprice_source_include_source',
]


class CountryAmount(BaseModel):
    """A converted amount for a specific country"""

    country: str
    amount: float


class ConvertResponse(BaseModel):
    """Response model for currency conversion"""

    model_config = ConfigDict(alias_generator=to_camel)

    success: Literal[True]
    raw_value: float
    rounded_value: float
    formatted_value: str


class ConvertErrorResponse(BaseModel):
    """Error response model for currency conversion"""

    success: Literal[False]
    error: str


_Row = TypeVar('_Row')


class OptimListResultInfo(BaseModel):
    """Pagination metadata returned by the Optim API."""

    count: int = Field(ge=0)
    page: int = Field(ge=1)
    per_page: int = Field(ge=1, le=100)
    total_count: int = Field(ge=0)


class OptimPage(BaseModel, Generic[_Row]):
    """One page of typed Optim records and its pagination metadata."""

    success: Literal[True]
    result: list[_Row]
    result_info: OptimListResultInfo


class OptimProduct(BaseModel):
    """A product configured for FairX price optimization."""

    customer_id: str
    product_id: str
    product_category: str
    product_name: str
    created_at: datetime
    updated_at: datetime


class HistoricalPricePoint(BaseModel):
    """
    An observed product price and its sales performance.

    Used to populate historical pricing data for FairX optimization algorithms.
    """

    customer_id: str
    product_id: str
    price_id: str
    price: float
    country_code: str
    impression_count: int
    sales_count: int
    start_date: datetime
    percent_assigned_variant: float
    created_at: datetime
    updated_at: datetime


class PriceRecommendation(BaseModel):
    """A FairX-recommended price for a product and country."""

    customer_id: str
    product_id: str
    country_code: str
    price_recommendation: float
    updated_at: datetime
    latest_historical_data_ts: datetime


class StripeCurrencyOptionCandidate(BaseModel):
    """A reviewed Stripe currency option derived from FairX recommendations."""

    product_id: str
    currency: str
    recommended_price: float
    stripe_unit_amount: int = Field(strict=True, ge=0)
    countries: list[str]


StripeCurrencyOptionPreview = StripeCurrencyOptionCandidate


class PublishedCountryPrice(BaseModel):
    """The approved charge expressed in the country's major currency unit."""

    model_config = ConfigDict(frozen=True)

    country_code: str = Field(pattern=r'^[A-Z]{3}$')
    price: float = Field(ge=0, allow_inf_nan=False)


class OptimPricePublication(BaseModel):
    """The FairX observations due after a confirmed Stripe price update."""

    model_config = ConfigDict(frozen=True)

    product_id: str
    published_at: AwareDatetime
    percent_assigned_variant: float = Field(ge=0, le=100)
    prices: tuple[PublishedCountryPrice, ...] = Field(min_length=1)


class CheckoutItem(BaseModel):
    """One cart entry for an Optim-priced Stripe Checkout Session."""

    model_config = ConfigDict(frozen=True)

    stripe_product_id: str = Field(min_length=1)
    fairx_product_id: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)


class ProductMapping(BaseModel):
    """A merchant's Stripe product ID to FairX product ID mapping."""

    model_config = ConfigDict(frozen=True)

    stripe_to_fairx: Mapping[str, str]

    @field_serializer('stripe_to_fairx')
    def _serialize_mapping(self, value: Mapping[str, str]) -> dict[str, str]:
        return dict(value)

    @field_validator('stripe_to_fairx')
    @classmethod
    def _validate_ids(cls, value: Mapping[str, str]) -> Mapping[str, str]:
        if not all(
            stripe_id and fairx_id for stripe_id, fairx_id in value.items()
        ):
            msg = 'Product IDs must be non-empty'
            raise ValueError(msg)
        return MappingProxyType(dict(value))


class CheckoutCart(BaseModel):
    """A validated cart that FairX can price for one country."""

    model_config = ConfigDict(frozen=True)

    country_code: str
    items: tuple[CheckoutItem, ...] = Field(
        min_length=1, max_length=CHECKOUT_MAX_LINE_ITEMS
    )

    @field_validator('country_code')
    @classmethod
    def _normalize_country_code(cls, value: str) -> str:
        if (alpha3 := alpha3_country_code(value)) is None:
            msg = f'Unknown country code: {value!r}'
            raise ValueError(msg)
        return alpha3
