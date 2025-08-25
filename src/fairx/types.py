"""Type hints"""

from dataclasses import dataclass
from typing import Literal


@dataclass
class ConvertErrorResponse:
    """Error response from /convert endpoint"""

    success: Literal[False]
    error: str
