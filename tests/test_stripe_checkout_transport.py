"""Exercise Stripe's request encoding for retried checkout attempts."""

from typing import cast
from unittest.mock import Mock
from urllib.parse import parse_qs

import httpx
import pytest
import stripe

from stripe import StripeClient
from stripe.params.checkout import SessionCreateParamsLineItem

from fairx import CheckoutCart, CheckoutItem, Client, PriceRecommendation
from tests.optim_test_fixtures import PRODUCT_ID, RECOMMENDATION_DEU


@pytest.mark.parametrize('pricing', ['convert', 'optim'])
@pytest.mark.parametrize('key', ['order-attempt-1', None])
def test_lost_response_reuses_header_and_session_payload(
    pricing: str, key: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[httpx.Request] = []

    def send(
        _: httpx.Client, request: httpx.Request, **_options: object
    ) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            msg = 'Response lost after the request was sent'
            raise httpx.ReadTimeout(msg, request=request)
        return httpx.Response(
            200,
            json={
                'object': 'checkout.session',
                'id': 'cs_test',
                'url': 'https://example.com/checkout',
            },
        )

    monkeypatch.setattr(httpx.Client, 'send', send)
    # Exercise the installed Stripe SDK in place of the suite's service fake.
    monkeypatch.setattr(
        stripe,
        'StripeClient',
        lambda *a, **kw: StripeClient(*a, **kw, max_network_retries=0),
    )
    client = Client(api_key='test_fairx', stripe_api_key='sk_test_transport')
    client.convert.amount = Mock(return_value=Mock(raw_value=25))
    client.optim.get_recommendation = Mock(
        return_value=PriceRecommendation.model_validate(RECOMMENDATION_DEU)
    )
    cart = CheckoutCart(
        country_code='DEU',
        items=(
            CheckoutItem(
                stripe_product_id='prod_a', fairx_product_id=PRODUCT_ID
            ),
        ),
    )
    # Convert supplies the currency required by Stripe's outbound type.
    items = [
        cast(
            'SessionCreateParamsLineItem',
            {
                'quantity': 1,
                'price_data': {'product': 'prod_a', 'unit_amount': 25},
            },
        )
    ]

    options: stripe.RequestOptions = {
        'api_key': 'sk_test_merchant',
        'stripe_account': 'acct_merchant',
        'stripe_version': '2025-03-31.basil',
        'headers': {'X-Test-Trace': 'merchant-attempt'},
        'max_network_retries': 0,
    }
    if key is not None:
        options['idempotency_key'] = key

    def checkout() -> stripe.checkout.Session:
        if pricing == 'optim':
            return client.stripe.optim_create_checkout_session(
                cart, mode='payment', **options
            )
        return client.stripe.create_checkout_session(
            'USA',
            'DEU',
            line_items=items,
            mode='payment',
            **options,
        )

    with pytest.raises(stripe.APIConnectionError):
        checkout()
    session = checkout()
    assert session.id == 'cs_test'
    assert session.url == 'https://example.com/checkout'
    assert len(requests) == 2
    for request in requests:
        assert request.url.path == '/v1/checkout/sessions'
        assert request.headers['Stripe-Account'] == 'acct_merchant'
        assert request.headers['Authorization'] == 'Bearer sk_test_merchant'
        assert request.headers['Stripe-Version'] == '2025-03-31.basil'
        assert request.headers['X-Test-Trace'] == 'merchant-attempt'
        if key is not None:
            assert request.headers['Idempotency-Key'] == key
    assert requests[0].content == requests[1].content
    fields = parse_qs(requests[1].content.decode())
    assert not {field.split('[')[0] for field in fields}.intersection(
        stripe.RequestOptions.__annotations__
    )
    assert fields['line_items[0][price_data][unit_amount]'] == ['2500']
