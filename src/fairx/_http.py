"""Shared FairX HTTP response handling."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from niquests import HTTPError

from fairx import exceptions

if TYPE_CHECKING:
    from niquests import Response


def error_message(response: Response) -> str:
    """Read either FairX error format, including validation details."""
    try:
        body = response.json()
    except ValueError:
        return ''
    if not isinstance(body, dict):
        return ''
    if isinstance(body.get('error'), str):
        return body['error']
    errors = body.get('errors')
    if not isinstance(errors, list):
        return ''
    return ', '.join(
        entry['message']
        for entry in errors
        if isinstance(entry, dict) and isinstance(entry.get('message'), str)
    )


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


def check_convert_response(response: Response) -> None:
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
