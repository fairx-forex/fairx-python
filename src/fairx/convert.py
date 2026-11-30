"""FairX Convert API operations."""

from __future__ import annotations

from http import HTTPStatus
from math import isfinite
from typing import TYPE_CHECKING

from niquests import HTTPError

from fairx import exceptions
from fairx._http import error_message
from fairx.models import ConvertResponse

if TYPE_CHECKING:
    from niquests import Response
    from pydantic.types import PositiveFloat

    from fairx.client import Client

MAX_CONVERT_AMOUNT = 10**12

_CONVERT_STATUS_ERRORS = {
    HTTPStatus.BAD_REQUEST: exceptions.DataValidationError,
    HTTPStatus.UNAUTHORIZED: exceptions.InvalidApiKeyError,
    HTTPStatus.PAYMENT_REQUIRED: exceptions.EntitlementRequiredError,
    HTTPStatus.UNPROCESSABLE_ENTITY: exceptions.InvalidAmountError,
    HTTPStatus.TOO_MANY_REQUESTS: exceptions.RateLimitExceededError,
    HTTPStatus.SERVICE_UNAVAILABLE: exceptions.ServiceUnavailableError,
}

_CONVERT_MESSAGE_ERRORS = {
    (
        HTTPStatus.UNAUTHORIZED,
        'Missing API key',
    ): exceptions.MissingApiKeyError,
    (
        HTTPStatus.PAYMENT_REQUIRED,
        'Expired API key',
    ): exceptions.ExpiredApiKeyError,
    (
        HTTPStatus.NOT_FOUND,
        'Source country not found',
    ): exceptions.InvalidSourceCountryError,
    (
        HTTPStatus.NOT_FOUND,
        'Target country not found',
    ): exceptions.InvalidTargetCountryError,
}


def _check_response(response: Response) -> None:
    """Translate Convert failures while retaining their HTTP cause."""
    try:
        response.raise_for_status()
    except HTTPError as error:
        status = response.status_code
        message = error_message(response)
        error_type = _CONVERT_MESSAGE_ERRORS.get(
            (status, message)
        ) or _CONVERT_STATUS_ERRORS.get(status)
        if error_type is None:
            raise
        raise error_type(message or HTTPStatus(status).phrase) from error


def amount(
    client: Client,
    source_country: str,
    target_country: str,
    amount: PositiveFloat,
) -> ConvertResponse:
    """Convert currency from source to target country"""
    if amount <= 0:
        msg = 'Amount must be positive'
        raise exceptions.InvalidAmountError(msg)
    if (
        isinstance(amount, bool)
        or amount > MAX_CONVERT_AMOUNT
        or not isfinite(amount)
    ):
        msg = 'Amount must be finite and at most 10^12 source major units'
        raise exceptions.InvalidAmountError(msg)
    response = client.http_client.get(
        f'/v1/convert/{source_country}/{amount}/{target_country}',
    )
    _check_response(response)
    return ConvertResponse.model_validate(response.json())


class ConvertOperations:
    """Regional price conversions for one FairX client."""

    def __init__(self, client: Client) -> None:
        """Bind the conversion operation to the parent client."""
        self.amount = client.convert_amount

    def __call__(
        self, source_country: str, target_country: str, amount: PositiveFloat
    ) -> ConvertResponse:
        """Preserve the original client.convert(...) call."""
        return self.amount(source_country, target_country, amount)
