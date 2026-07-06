"""Models defining the shape of data"""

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
