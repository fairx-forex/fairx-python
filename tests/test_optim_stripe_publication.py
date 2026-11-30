"""Check publication against Stripe's Price response and request encoding."""

from unittest.mock import Mock
from urllib.parse import parse_qs

import httpx
import pytest
import stripe

from stripe import StripeClient

from fairx import Client, StripeCurrencyOptionCandidate, exceptions
from fairx.models import SameCurrencyPolicy
from tests.optim_test_fixtures import PRODUCT_ID


@pytest.mark.parametrize(
    ('base_decimal', 'include_eur', 'active', 'error_message'),
    [
        ('3000', True, True, 'replacement'),
        ('2500.125', True, True, 'replacement'),
        (None, True, True, 'replacement'),
        ('2500', True, True, None),
        ('2500', False, True, None),
        ('2500', False, False, 'archived'),
        ('2500', True, False, 'archived'),
    ],
)
def test_default_currency_publication(
    monkeypatch: pytest.MonkeyPatch,
    base_decimal: str | None,
    error_message: str | None,
    *,
    include_eur: bool,
    active: bool,
) -> None:
    requests: list[httpx.Request] = []

    def send(
        _: httpx.Client, request: httpx.Request, **_options: object
    ) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                'object': 'price',
                'id': 'price_test',
                'active': active,
                'currency': 'usd',
                'unit_amount': None if base_decimal is None else 2500,
                'unit_amount_decimal': base_decimal,
            },
        )

    monkeypatch.setattr(httpx.Client, 'send', send)
    monkeypatch.setattr(stripe, 'StripeClient', StripeClient)
    client = Client(api_key='test_fairx', stripe_api_key='sk_test')
    history = Mock(return_value=[])
    monkeypatch.setattr(client.optim, 'list_historical_prices', history)
    usd = StripeCurrencyOptionCandidate(
        product_id=PRODUCT_ID,
        currency='usd',
        stripe_unit_amount=2500,
        recommended_price=25,
        countries=['USA'],
    )
    eur = usd.model_copy(update={'currency': 'eur', 'countries': ['DEU']})
    candidates = [eur, usd] if include_eur else [usd]
    if error_message:
        create_history = Mock()
        monkeypatch.setattr(
            client.optim, 'create_historical_price', create_history
        )
        error_type = (
            exceptions.OptimPriceReplacementRequiredError
            if active
            else exceptions.OptimInvalidPriceError
        )
        with pytest.raises(error_type, match=error_message):
            client.stripe.optim_apply_prices('price_test', candidates)
        assert [r.method for r in requests] == ['GET']
        history.assert_not_called()
        create_history.assert_not_called()
    else:
        publication = client.stripe.optim_publish_prices(
            'price_test', candidates
        )
        assert [p.country_code for p in publication.prices] == (
            ['DEU', 'USA'] if include_eur else ['USA']
        )
        assert [r.method for r in requests] == (
            ['GET', 'POST'] if include_eur else ['GET']
        )
        if include_eur:
            assert parse_qs(requests[1].content.decode()) == {
                'currency_options[eur][unit_amount]': ['2500']
            }
    assert all(r.url.path == '/v1/prices/price_test' for r in requests)


@pytest.mark.parametrize(
    (
        'default_amount',
        'targets',
        'policy',
        'expected_error',
        'expected_options',
    ),
    [
        (1000, {'DEU'}, 'preserve_source', None, {'eur': 925}),
        (1000, {'ECU'}, 'preserve_source', None, {}),
        (
            1200,
            {'DEU'},
            'preserve_source',
            exceptions.StripePriceReplacementRequiredError,
            {},
        ),
        (
            1000,
            {'DEU', 'ECU'},
            'reprice_source_target_only',
            exceptions.StripePriceReplacementRequiredError,
            {},
        ),
        (
            925,
            {'DEU', 'ECU'},
            'reprice_source_target_only',
            None,
            {'eur': 925},
        ),
        (
            None,
            {'DEU'},
            'preserve_source',
            exceptions.StripeInvalidPriceError,
            {},
        ),
    ],
)
def test_convert_price_update(
    monkeypatch: pytest.MonkeyPatch,
    default_amount: int | None,
    targets: set[str],
    policy: SameCurrencyPolicy,
    expected_error: type[Exception] | None,
    expected_options: dict[str, int],
) -> None:
    requests: list[httpx.Request] = []

    def send(
        _: httpx.Client, request: httpx.Request, **_options: object
    ) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                'object': 'price',
                'id': 'price_test',
                'currency': 'usd',
                'active': default_amount is not None,
                'unit_amount': default_amount,
                'unit_amount_decimal': str(default_amount or 0),
            },
        )

    monkeypatch.setattr(httpx.Client, 'send', send)
    monkeypatch.setattr(stripe, 'StripeClient', StripeClient)
    client = Client(api_key='test', stripe_api_key='sk_test')
    monkeypatch.setattr(
        client.convert, 'amount', Mock(return_value=Mock(raw_value=9.25))
    )

    def update() -> None:
        client.stripe.update_multicurrency_prices(
            'price_test', 10.0, 'USA', targets, same_currency_policy=policy
        )

    if expected_error:
        with pytest.raises(expected_error):
            update()
    else:
        update()
    assert [request.method for request in requests] == (
        ['GET', 'POST'] if expected_options else ['GET']
    )
    if expected_options:
        assert parse_qs(requests[1].content.decode()) == {
            f'currency_options[{currency}][unit_amount]': [str(amount)]
            for currency, amount in expected_options.items()
        }
