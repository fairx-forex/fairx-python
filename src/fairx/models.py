"""Models defining the shape of data"""

from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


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
