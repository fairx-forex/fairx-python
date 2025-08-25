"""Named exceptions"""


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
