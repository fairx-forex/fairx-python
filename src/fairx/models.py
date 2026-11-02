"""Models defining the shape of data"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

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
    stripe_unit_amount: int
    countries: list[str]


StripeCurrencyOptionPreview = StripeCurrencyOptionCandidate
