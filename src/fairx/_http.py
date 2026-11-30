"""Shared FairX HTTP response handling."""

from __future__ import annotations

from typing import TYPE_CHECKING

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
