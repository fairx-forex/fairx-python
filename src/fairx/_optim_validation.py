"""Validation shared by Optim requests and price publication."""

from math import isfinite
from uuid import UUID

from fairx import exceptions

OPTIM_MIN_PERCENT_ASSIGNED_VARIANT = 0.0
OPTIM_MAX_PERCENT_ASSIGNED_VARIANT = 100.0
COUNTRY_CODE_LENGTH = 3
UUID_MAX_INT = (1 << 128) - 1


def uuid_segment(value: str) -> str:
    """Validate and normalise an Optim UUID for a request path."""
    msg = f'Expected an Optim UUID, got {value!r}'
    try:
        parsed = UUID(value)
    except (AttributeError, TypeError, ValueError) as error:
        raise exceptions.OptimValidationError(msg) from error
    # FairX accepts RFC 9562 versions 1-8 and the Nil and Max UUIDs.
    if parsed.int not in (0, UUID_MAX_INT) and parsed.version not in range(
        1, 9
    ):
        raise exceptions.OptimValidationError(msg)
    return str(parsed)


def normalise_country_code(value: str) -> str:
    """Validate and normalise a three-letter country code."""
    if not (
        len(value) == COUNTRY_CODE_LENGTH
        and value.isascii()
        and value.isalpha()
    ):
        msg = f'Expected a three-letter country code, got {value!r}'
        raise exceptions.OptimValidationError(msg)
    return value.upper()


def validate_price(value: float) -> None:
    """Check a FairX price before publication or storage."""
    if isinstance(value, bool) or not isfinite(value) or value < 0:
        msg = f'price must be greater than or equal to 0; got {value}'
        raise exceptions.OptimInvalidPriceError(msg)


def validate_count(field_name: str, value: int) -> None:
    """Check an integer observation count or minor-unit amount."""
    if type(value) is not int:
        msg = f'{field_name} must be an integer; got {value!r}'
        raise exceptions.OptimInvalidCountError(msg)
    if value < 0:
        msg = f'{field_name} must be greater than or equal to 0; got {value}'
        raise exceptions.OptimInvalidCountError(msg)


def validate_percent_assigned_variant(value: float) -> None:
    """Check the traffic percentage assigned to a price."""
    if (
        isinstance(value, bool)
        or not isfinite(value)
        or value < OPTIM_MIN_PERCENT_ASSIGNED_VARIANT
        or value > OPTIM_MAX_PERCENT_ASSIGNED_VARIANT
    ):
        msg = (
            'percent_assigned_variant must be between '
            f'{OPTIM_MIN_PERCENT_ASSIGNED_VARIANT:.0f} and '
            f'{OPTIM_MAX_PERCENT_ASSIGNED_VARIANT:.0f};'
            f' got {value}'
        )
        raise exceptions.OptimInvalidPercentAssignedVariantError(msg)
