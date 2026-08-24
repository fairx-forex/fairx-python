"""FairX Price Optimization integration"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from fairx.models import PriceRecommendation


class PricingProvider(Protocol):
    """Interface for payment provider adapters that consume FairX recommendations."""

    def preview(
        self,
        recommendations: list[PriceRecommendation],
    ) -> list[Any]: ...

    def apply(
        self,
        recommendations: list[PriceRecommendation],
    ) -> None: ...

    def checkout(
        self,
        recommendation: PriceRecommendation,
        **kwargs: Any,
    ) -> None: ...
