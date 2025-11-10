"""Test the Stripe API integration."""

import pytest
import respx

from httpx import Response
from pydantic import ValidationError

from fairx import Client, exceptions
from fairx.stripe import update_multicurrency_prices


# Create a mock stripe to be used in the tests
@pytest.fixture
def mock_stripe_client()


# Test: API key management
# Does your code properly set stripe API key before making the calls?

# Test: Correct API calls
# Does your code call stripe.Price.modify() with the right parameters?

# Test: Data Transformation
# Does your code properly convert currency amounts?

# Test: Integration logic
# Does your code call the FairX conversion API for each currency?

# Test: Error Handling (+Include handling stripe errors)
# Does your code handle errors properly and avoid calling Stripe when it shouldn't?


