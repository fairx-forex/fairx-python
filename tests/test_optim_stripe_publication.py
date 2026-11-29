"""Check publication against Stripe's Price response and request encoding."""

from unittest.mock import Mock
from urllib.parse import parse_qs

import httpx
import pytest
import stripe

from stripe import StripeClient

from fairx import Client, StripeCurrencyOptionCandidate, exceptions
from tests.optim_test_fixtures import PRODUCT_ID


@pytest.mark.parametrize(
    ('base_decimal', 'include_eur', 'requires_replacement'),
    [
        ('3000', True, True),
        ('2500.125', True, True),
        (None, True, True),
        ('2500', True, False),
        ('2500', False, False),
    ],
)
def test_default_currency_publication(
    monkeypatch: pytest.MonkeyPatch,
    base_decimal: str | None,
    *,
    include_eur: bool,
    requires_replacement: bool,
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
                'unit_amount': None if base_decimal is None else 2500,
                'unit_amount_decimal': base_decimal,
            },
        )

    monkeypatch.setattr(httpx.Client, 'send', send)
    monkeypatch.setattr(stripe, 'StripeClient', StripeClient)
    client = Client(api_key='test_fairx', stripe_api_key='sk_test')
    history = Mock()
    monkeypatch.setattr(client, 'optim_list_historical_prices', history)
    usd = StripeCurrencyOptionCandidate(
        product_id=PRODUCT_ID,
        currency='usd',
        stripe_unit_amount=2500,
        recommended_price=25,
        countries=['USA'],
    )
    eur = usd.model_copy(update={'currency': 'eur', 'countries': ['DEU']})
    candidates = [eur, usd] if include_eur else [usd]
    if requires_replacement:
        with pytest.raises(exceptions.OptimPriceReplacementRequiredError):
            client.optim_apply_stripe_prices('price_test', candidates)
        assert [r.method for r in requests] == ['GET']
        history.assert_not_called()
    else:
        publication = client.optim_publish_stripe_prices(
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
