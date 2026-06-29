"""General purpose helper functions for unit tests"""

import pytest

from fairx.stripe import (
    country_to_currency_code,
)


class TestCountryToCurrencyCode:
    """Tests for country_to_currency_code utility"""

    def test_valid_country_returns_lowercase_currency(self) -> None:
        """Validate that country code returns currency code in lowercase"""
        assert country_to_currency_code('USA') == 'usd'

    def test_valid_country_case_insensitive(self) -> None:
        """Validate that country code lookup is case-insensitive"""
        assert country_to_currency_code('deu') == 'eur'

    def test_unknown_country_raises_value_error(self) -> None:
        """Validate that unknown country code raises ValueError"""
        with pytest.raises(ValueError, match='Unknown country code'):
            country_to_currency_code('ZZZ')
