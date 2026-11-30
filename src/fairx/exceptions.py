"""Named exceptions"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fairx.models import OptimPricePublication


class FairXError(Exception):
    """Base class for all FairX exceptions"""


class ApiKeyError(FairXError):
    """Exception raised for errors related to the API key"""


class MissingApiKeyError(ApiKeyError):
    """Exception raised for a missing API key"""


class InvalidApiKeyError(ApiKeyError):
    """Exception raised for an invalid API key"""


class ExpiredApiKeyError(ApiKeyError):
    """Exception raised for an expired API key"""


class EntitlementRequiredError(FairXError):
    """The API key lacks the required billing entitlement."""


class ServiceUnavailableError(FairXError):
    """The FairX API is temporarily unavailable."""


class RateLimitExceededError(FairXError):
    """Exception raised when the rate limit is exceeded"""


class DataValidationError(FairXError):
    """Exception raised for data validation errors"""


class InvalidAmountError(DataValidationError):
    """Exception raised for an invalid currency amount"""


class InvalidSourceCountryError(DataValidationError):
    """Exception raised for an invalid source country"""


class InvalidTargetCountryError(DataValidationError):
    """Exception raised for an invalid target country"""


class StripeInputError(DataValidationError):
    """Parent for exceptions raised for invalid input to Stripe methods"""


class StripeInvalidPriceError(StripeInputError):
    """The Stripe Price cannot accept the requested update."""


class StripePriceReplacementRequiredError(StripeInvalidPriceError):
    """The requested default amount requires a replacement Stripe Price."""


class StripeDependencyError(ImportError):
    """The Stripe operation requires the optional SDK dependencies."""

    def __init__(self) -> None:
        """Explain how to install a compatible Stripe SDK and transport."""
        super().__init__("Install 'fairx[stripe]' to use Stripe operations")


class StripeMissingApiKeyError(StripeInputError):
    """Exception raised when the Stripe API key is missing"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__('Stripe API key is not configured')


class StripeLineItemsMissingError(StripeInputError):
    """Raised when line_items is missing in Stripe checkout session creation"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'line_items must be provided for Stripe checkout session creation'
        )


class StripePriceTypeIncludedError(StripeInputError):
    """Raised when a Stripe Price object is included in line_items"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'FairX requires inline price_data;'
            ' existing Stripe Price objects cannot be adjusted.'
        )


class StripePriceDataMissingError(StripeInputError):
    """Exception raised when price_data is missing in line_items"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'line_items must include price_data'
            ' for Stripe checkout session creation'
        )


class StripeCurrencyIncludedError(StripeInputError):
    """Exception raised when a currency is included in price_data"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'Do not specify price_data.currency;'
            ' FairX determines the checkout currency.'
        )


class StripeUnitAmountDecimalIncludedError(StripeInputError):
    """Exception raised when unit_amount_decimal is included in price_data"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'Do not specify price_data.unit_amount_decimal;'
            ' FairX uses unit_amount instead.'
        )


class StripeUnitAmountMissingError(StripeInputError):
    """Exception raised when unit_amount is missing in price_data"""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message"""
        super().__init__(
            'line_items must include price_data.unit_amount'
            ' for Stripe checkout session creation'
        )


class StripeSameCountryError(StripeInputError):
    """Raised when Checkout source and transaction countries match."""

    def __init__(self) -> None:
        """Initialize the exception with a preconfigured message."""
        super().__init__('transaction_country must differ from source_country')


class OptimError(FairXError):
    """Base class for Optim API exceptions"""


class OptimPublicationHistoryError(OptimError):
    """Stripe confirmed the update, but FairX history is incomplete."""

    def __init__(self, publication: OptimPricePublication) -> None:
        """Retain the receipt needed to retry the FairX history write."""
        self.publication = publication
        super().__init__(
            'Stripe updated the price. Retry '
            'client.optim.record_published_prices with the attached '
            'publication.'
        )


class OptimEntitlementRequiredError(
    OptimError, EntitlementRequiredError, ExpiredApiKeyError
):
    """Raised when the API key lacks the required billing entitlement."""


class OptimServiceUnavailableError(OptimError, ServiceUnavailableError):
    """Raised when FairX cannot serve an Optim request at present."""


class OptimValidationError(OptimError, DataValidationError):
    """Base class for invalid Optim client input"""


class OptimInvalidPriceError(OptimValidationError):
    """Exception raised for invalid Optim price input"""


class OptimPriceReplacementRequiredError(
    OptimInvalidPriceError, StripePriceReplacementRequiredError
):
    """The requested base amount requires a new Stripe Price."""


class OptimInvalidPercentAssignedVariantError(OptimValidationError):
    """Exception raised for invalid percent_assigned_variant input"""


class OptimInvalidCountError(OptimValidationError):
    """Exception raised for invalid Optim count input"""


class OptimInvalidPaginationError(OptimValidationError):
    """Exception raised for invalid Optim pagination input"""


class OptimInvalidTimestampError(OptimValidationError):
    """Exception raised for invalid Optim timestamp input"""


class OptimInvalidCheckoutError(OptimValidationError):
    """Exception raised for invalid Optim checkout input"""


class OptimProductNotFoundError(OptimError):
    """Exception raised when a FairX Optim product is not found"""


class OptimHistoricalPriceNotFoundError(OptimError):
    """Exception raised when a historical price record is not found"""


class OptimRecommendationNotFoundError(OptimError):
    """Exception raised when a pricing recommendation is not found"""
