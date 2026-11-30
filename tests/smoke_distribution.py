"""Check the installed distribution in a clean consumer environment."""

import sys

from importlib.metadata import distribution
from importlib.resources import files
from importlib.util import find_spec

from fairx import Client


def main(profile: str) -> None:
    """Exercise the core SDK and the requested optional installation."""
    package = distribution('fairx')
    assert package.metadata['Description-Content-Type'] == 'text/markdown'
    assert package.metadata['Description'].strip()
    assert package.metadata['License-Expression'] == 'MIT'
    assert any(
        path.name == 'LICENSE' and path.locate().is_file()
        for path in package.files or ()
    )
    assert files('fairx').joinpath('py.typed').is_file()

    if profile == 'core':
        assert find_spec('stripe') is None
        client = Client(api_key='test')
        assert not hasattr(client, 'stripe')
    else:
        assert profile == 'stripe'
        client = Client(api_key='test', stripe_api_key='sk_test_example')
        assert callable(client.stripe.create_checkout_session)
        assert client.stripe.optim_preview_prices([]) == []

    assert callable(client.convert.amount)
    assert client.optim.get_recommendations_for_countries('unused', []) == {}


if __name__ == '__main__':
    main(sys.argv[1])
