# FairX Python SDK

[![CI][ci-badge]][ci]
[![PyPI version][pypi-badge]][pypi]
[![Python versions][python-badge]][pypi]
[![Coverage threshold of 95%][coverage-badge]][ci]
[![MIT licence][licence-badge]][licence]

[ci]: https://github.com/fairx-forex/fairx-python/actions/workflows/ci.yaml
[ci-badge]: https://github.com/fairx-forex/fairx-python/actions/workflows/ci.yaml/badge.svg?branch=main
[pypi]: https://pypi.org/project/fairx/
[pypi-badge]: https://img.shields.io/pypi/v/fairx
[python-badge]: https://img.shields.io/pypi/pyversions/fairx
[coverage-badge]: https://img.shields.io/badge/coverage%20threshold-95%25-blue
[licence-badge]: https://img.shields.io/badge/licence-MIT-blue
[licence]: https://github.com/fairx-forex/fairx-python/blob/main/LICENSE

FairX converts prices between regional markets using the buying power of
customers in each country. The Python SDK gives you access to the Convert and
Optim APIs and an optional Stripe integration for multicurrency pricing.

---

## Calling the API

Install the core SDK with `uv add fairx` or `python -m pip install fairx`,
then set `FAIRX_API_KEY`. Each operation has a namespaced method and a
prefixed shortcut on the same client.

| Module | Namespaced method | Shortcut |
| --- | --- | --- |
| `fairx.convert` | `client.convert.amount` | `client.convert_amount` |
| `fairx.optim` | `client.optim.list_products` | `client.optim_list_products` |
| `fairx.stripe` | `client.stripe.optim_apply_prices` | `client.stripe_optim_apply_prices` |

This converts a US price of 100 dollars to a UK price in pounds.

```python
from fairx import Client

client = Client()
price = client.convert_amount('USA', 'GBR', 100)
print(price.formatted_value)
```

Install the optional Stripe SDK with `uv add 'fairx[stripe]'` to enable
`client.stripe` and the corresponding `client.stripe_*` shortcuts. Local
price previews work immediately. Stripe API calls require a Stripe key and a
working HTTP transport.

## Why this integration exists

Payment providers and e-commerce platforms work with **currency codes** (ISO 4217: `usd`, `eur`, `jpy`). FairX is a pricing engine that works with **country codes** (ISO 3166-1 alpha-3: `USA`, `DEU`, `JPN`). The difference matters: a currency code tells you what denomination to charge in, but it says nothing about whether that amount is fair to the customer paying it.

FairX bridges this gap. When you call `update_multicurrency_prices`, this SDK:

1. Accepts a source country and a set of target countries.
2. Calls FairX to compute a fair price for each target country, denominated in that country's currency.
3. Groups target countries by their shared currency, because platforms use currency codes as keys; not country codes.
4. Resolves each currency group down to a single amount using a configurable strategy.
5. Converts the resolved amounts to minor units, checks the Stripe Price's
   default amount, and updates its additional currency options.

---

## Same-currency collisions

Some target countries share a currency with the source country. For example, the US Dollar (`usd`) is used in the USA, Ecuador, El Salvador, and Panama. If `USA` is your source country and `ECU` is a target, both resolve to `usd`; a **same-currency collision**.

Without a declared policy, the source-currency entry set from your source price would be silently overwritten by ECU's FairX conversion result, repricing your home market without warning.

The `same_currency_policy` parameter determines the source-currency amount.
When that currency is the Stripe Price's default, a change requires a new
Price. The SDK raises `StripePriceReplacementRequiredError` before writing
any currency options and gives the required amount in minor units.

### `preserve_source` *(default)*

Target countries whose currency matches the source currency are skipped entirely. The source-currency price is never modified.

```python
# USA ($10.00) → DEU (EUR), ECU (USD collision)
# Result: eur = €9.20, usd = $10.00 (ECU skipped)
client.stripe.update_multicurrency_prices(
    price_id='price_xxx',
    new_amount=10.00,
    source_country='USA',
    target_countries={'DEU', 'ECU'},
    same_currency_policy='preserve_source',  # default
)
```

**Why this is the default:** Repricing the source currency has direct revenue consequences for your home market. A customer setting up multicurrency pricing for the first time should not have their domestic price silently moved by a same-currency foreign market they may not have known was in scope. The default must be safe and predictable. Opting in to source-currency repricing is an explicit, informed decision.

**Trade-off:** Customers in Ecuador, El Salvador, or Panama, for example, will pay the same price as US customers; even if FairX's rate suggests a lower price would be more equitable. This is a deliberate choice to protect your home-market price, at the cost of fairness in same-currency foreign markets. If serving those markets fairly matters to you, use one of the repricing policies below.

**When to use:** When your home-market price is fixed and fair repricing only applies where a distinct currency exists.

---

### `reprice_source_target_only`

The SDK converts the same-currency target countries and excludes the source
country from the pool. It applies `currency_resolution_strategy` to the
results to determine the requested source-currency amount.

```python
# USA ($10.00) → ECU: FairX(USA→ECU) = $7.40
# A $10.00 USD default requires a replacement Price at $7.40.
client.stripe.update_multicurrency_prices(
    price_id='price_xxx',
    new_amount=10.00,
    source_country='USA',
    target_countries={'DEU', 'ECU'},
    same_currency_policy='reprice_source_target_only',
)
```

**When to use:** When fair repricing is the explicit goal and you accept that the source-currency price may move. This is the intended FairX behavior for USD zones, where the same-currency targets (Ecuador ~18M, El Salvador ~6M, Panama ~4M) are far smaller than the USA (~335M). If the source country were included in the pool, its population weight would overwhelm all target countries combined and the price would barely move; defeating the purpose.

**Trade-off:** You can make the decision to favor foreign customers (here, US customers) if you accept that your local customers also pay the lower, Ecuador-derived price. This decision is yours, and the defaults are intentional: FairX's position is that no market should be systematically overcharged, and the fairest single price for a shared currency is derived from all markets that use it, whereby excluding the source country itself can be beneficial if there is vast disparity in population or economic strength in countries that share the same currency. The original pricing decision should not anchor the result of the optimized price.

---

### `reprice_source_include_source`

The source country's original amount is added as an extra data point alongside the same-currency target countries. All values are resolved together using `currency_resolution_strategy`.

```python
# ITA (€10.00) → DEU (EUR), FRA (EUR), ESP (EUR): all EUR collision
# Pool: ITA €10.00, DEU FairX result, FRA FairX result, ESP FairX result
# Result: eur weighted by population; Italy (~60M) has proportional voice
client.stripe.update_multicurrency_prices(
    price_id='price_xxx',
    new_amount=10.00,
    source_country='ITA',
    target_countries={'DEU', 'FRA', 'ESP'},
    same_currency_policy='reprice_source_include_source',
)
```

With `population_weighted_mean`, the aggregation pool and its weights look like this:

| Country | Population | Role | Amount in pool |
|---|---|---|---|
| Italy *(source)* | ~60M | 23% weight | €10.00 (original) |
| Germany *(target)* | ~84M | 33% weight | FairX(ITA→DEU) |
| France *(target)* | ~68M | 26% weight | FairX(ITA→FRA) |
| Spain *(target)* | ~47M | 18% weight | FairX(ITA→ESP) |

Italy's €10.00 carries ~23% of the total weight; a meaningful voice, not drowned out. The final price blends all four markets in proportion to their size.

**When to use:** When the source country is a comparable peer to same-currency targets and its market should retain proportional influence over the final price. This applies to Eurozone scenarios (where no single country dominates) and CFA franc zones (XAF, XOF). Avoid for USD-source scenarios where the USA (~335M) would account for ~90% of the combined population weight, overwhelming all same-currency targets combined (~30M) and producing a price that barely moves.

**Trade-off:** Slightly more complex to reason about than `reprice_source_target_only`. Because the source country's original price participates in the pool, it can raise the final result compared to using target-country rates alone; which is exactly the point when the source market is a meaningful economic peer.

---

## Real-world same-currency zones

Only three currency zones produce same-currency collisions at meaningful scale. Each has different population dynamics that should inform your policy choice.

### USD; Asymmetric (source dominates)

| Country | Population | Typical role |
|---|---|---|
| USA | ~335M | Source |
| Ecuador | ~18M | Target |
| El Salvador | ~6M | Target |
| Panama | ~4M | Target |

The USA accounts for roughly 90% of the combined population. If you use `reprice_source_include_source` with `population_weighted_mean`, the source price so heavily dominates the pool that the final EUR amount barely changes. **Use `reprice_source_target_only`** when your source is USA; the target countries are the entire basis for the repriced amount.

### EUR; Balanced (no country dominates)

| Country | Population | Share of major Eurozone |
|---|---|---|
| Germany | ~84M | 33% |
| France | ~68M | 26% |
| Italy | ~60M | 23% |
| Spain | ~47M | 18% |

No single country controls the EUR price. If Italy is the source and the others are targets, Italy contributes ~23% of the total weight under `population_weighted_mean`; a proportional voice that neither dominates nor disappears. Both `reprice_source_target_only` and `reprice_source_include_source` are defensible here. **`reprice_source_include_source` with `population_weighted_mean`** gives the most economically coherent result, since the source country has legitimate market weight.

### XAF; Central African CFA Franc (balanced)

| Country | Population |
|---|---|
| Cameroon | ~27M |
| Chad | ~17M |
| Republic of the Congo | ~6M |
| Central African Republic | ~5M |
| Gabon | ~2.3M |
| Equatorial Guinea | ~1.5M |

Cameroon is the largest at ~46% of the zone total, but not dominant enough to distort `population_weighted_mean` significantly. **`reprice_source_include_source`** is the fair choice; no single country overwhelms the others.

### XOF; West African CFA Franc (most balanced)

| Country | Population |
|---|---|
| Côte d'Ivoire | ~27M |
| Niger | ~25M |
| Burkina Faso | ~22M |
| Mali | ~22M |
| Senegal | ~17M |
| Benin | ~13M |
| Togo | ~8M |
| Guinea-Bissau | ~2M |

Eight countries with no clear dominant market. **`reprice_source_include_source` with `population_weighted_mean`** gives the most nuanced and equitable result across this diverse region.

> **Note:** XAF and XOF are both pegged 1:1 to each other, but they are distinct ISO 4217 currency codes. Payment platforms treat them as separate currencies; a price set in XAF does not automatically apply to XOF.

---

## Currency resolution strategy

When multiple target countries share a currency, their FairX conversion results must be collapsed to a single amount. The `currency_resolution_strategy` parameter controls how.

This parameter applies in two situations:

- Multiple target countries share a currency (e.g. DEU and FRA both resolve to `eur`).
- `same_currency_policy` is `reprice_source_target_only` or `reprice_source_include_source` and one or more target countries share the source currency.

### `population_weighted_mean` *(default)*

Each country's FairX conversion result is weighted by its population. Larger markets have proportionally more influence on the final price.

**When to use:** This is the right default for most cases. When you add a large country like Germany (~84M) to your EUR targets, it moves the price more than adding Malta (~500K). The effect of each country you include is proportional and predictable; you are not taking an outsized risk by including a smaller country with a weaker economy, because its weight in the final price reflects its actual market size.

**Avoid when:** You have a specific business reason to treat all markets as equal regardless of size, or when you are working with a very small set of countries and want full control over the outcome.

### `median`

Sort all conversion results and pick the middle value. If there is an even number of results, take the mean of the two middle values.

**When to use:** When you want a result that is robust against a single outlier country with an unusually high or low FairX rate. Useful if one country in a group has an exchange rate anomaly you do not want to distort the final price.

**Avoid when:** The countries in the group vary significantly in size. `median` treats a country with 2 million people identically to one with 80 million; the final price is determined by whichever country happens to land in the middle of a sorted list, which may not reflect your customer base at all.

### `highest`

Use the largest converted amount from all countries in the group.

**When to use:** When you want the most conservative outcome; never pricing below what any single market in the group would imply. Appropriate if you are entering a new currency zone cautiously and prefer to err on the side of a higher price until you have more data.

**Avoid when:** The group contains large, economically diverse countries where the highest rate belongs to a very small market. You may end up overcharging the majority of customers in that currency zone to match a fringe rate.

### `lowest`

Use the smallest converted amount from all countries in the group.

**When to use:** When accessibility is the primary goal and you are willing to accept the lowest rate any market in the group suggests. Can be appropriate for consumer-facing products in highly price-sensitive currency zones.

**Avoid when:** The group contains a very small country with an unusually weak economy; its rate could drive the price down for all customers across a much larger market.

---

### Choosing a strategy: summary

| Strategy | Best for | Avoid when |
|---|---|---|
| `population_weighted_mean` | Most cases; proportional, market-aware | You want equal weight per country |
| `median` | Outlier resistance, small uniform groups | Countries in the group vary widely in size |
| `highest` | Cautious market entry | One small country has an outlier-high rate |
| `lowest` | Maximum accessibility | One small country has an outlier-low rate |

---

## Policy selection guide

| Scenario | Recommended policy |
|---|---|
| Home-market price must never change | `preserve_source` *(default)* |
| Source is USA, targets include ECU / SLV / PAN | `reprice_source_target_only` |
| Source is a Eurozone country | `reprice_source_include_source` |
| Source is an XAF or XOF country | `reprice_source_include_source` |

---

## Using the Optim API

Install the core SDK with `uv add fairx` and set `FAIRX_API_KEY` to a key with
an active API billing entitlement. Every client exposes the Optim API under
`client.optim`. The API assigns a UUID to each product and each price
observation. Keep those IDs for subsequent reads, updates, and deletes.

```python
from datetime import datetime, timezone

from fairx import Client

client = Client()
product = client.optim.create_product('Annual membership', 'Subscriptions')
observation = client.optim.create_historical_price(
    product.product_id,
    price=99.0,
    country_code='GBR',
    start_date=datetime.now(timezone.utc),
    percent_assigned_variant=100,
)
client.optim.update_historical_price(
    product.product_id,
    observation.price_id,
    impression_count=240,
    sales_count=8,
)
```

Enter Optim prices in the currency FairX assigns to the country. Use a
three-letter country code and a timezone-aware timestamp. The API defaults
omitted counts to zero on creation.
On update, pass only the fields you want to change.

### Reading recommendations

Once FairX has a recommendation for the product and country, retrieve it with
`client.optim.get_recommendation(product.product_id, 'GBR')`. Its
`price_recommendation` is the recommended amount, and
`latest_historical_data_ts` identifies the latest historical data it uses.
An unavailable recommendation raises `OptimRecommendationNotFoundError` from
`fairx.exceptions`.

### Listing products, observations, and recommendations

On `client.optim`, `list_products_page`, `list_historical_prices_page`, and
`list_recommendations_page` return an `OptimPage`. Read the records from
`result` and the page number, page size, row count, and total matching
count from `result_info`. Pages start at 1 and accept up to 100 records.

```python
page = client.optim.list_products_page(
    product_category='Subscriptions',
    search='membership',
    order_by='product_name',
    order_by_direction='asc',
)
for entry in page.result:
    print(entry.product_id, entry.product_name)
```

`client.optim.list_products` and `client.optim.list_historical_prices` return
the records on one page. `client.optim.get_recommendations` fetches every
matching page.
Products and historical prices also have individual `client.optim.get_*`,
`client.optim.update_*`, and `client.optim.delete_*` methods.
See the [FairX API contract](https://api.fairx.forex/openapi.json) for the
available filters and sort fields.

## Using with Stripe

### Installation

Install the SDK with the Stripe extra:

```bash
uv add 'fairx[stripe]'
```

### Configuration

Set `FAIRX_API_KEY` and `STRIPE_API_KEY` in your environment before starting
Python. For the examples below, use a Stripe test secret key (`sk_test_…`)
and a Price ID from the same Stripe sandbox.

```python
from fairx import Client

client = Client()
```

You can also pass the keys to `Client` as `api_key` and `stripe_api_key`.

### Updating a Stripe price

Pass the existing Stripe Price ID and the base amount in the source country's
major currency units. The SDK converts prices for the target markets, applies
your resolution strategy, and retrieves the Price. If the requested default
amount differs from the existing one, create a replacement Price and use its ID.
An archived Price raises `StripeInvalidPriceError`.
Both price exceptions are available from `fairx.exceptions`.

```python
client.stripe.update_multicurrency_prices(
    price_id='price_1Abc123',
    new_amount=29.99,
    source_country='USA',
    target_countries={'DEU', 'FRA', 'JPN', 'CAN', 'GBR'},
)
```

For an active USD Price at $29.99, this call updates the EUR, JPY, CAD, and
GBP options together. A matching default with no additional currencies
requires only the Price lookup.

### Creating a Convert-priced checkout

Pass each line item's `price_data.unit_amount` in the source currency's
Stripe minor units. `client.stripe.create_checkout_session` returns the
Stripe Checkout Session. For hosted checkout, redirect the customer to
`session.url`.

### Staged Optim recommendations

For `client.stripe.optim_create_product`, pass the name and category from your
own catalogue, including the required `product_name` keyword. The SDK checks
that your Stripe credentials can read the product, then sends only those two
catalogue fields to FairX. For checkout, use a country your customer supplied
to your store. Keep Stripe payment details and Stripe-generated risk data
out of FairX requests. [Stripe Services Agreement](https://stripe.com/legal/ssa)

Optim recommendation publication is deliberately split into separate calls. Your backend can retain the recommendations and candidates, present them for review, and pass only the approved candidates to Stripe:

```python
recommendations_by_country = client.optim.get_recommendations_for_countries(
    'fairx_product_id',
    ['DEU', 'FRA', 'JPN'],
)
candidates = client.stripe.optim_preview_prices(
    list(recommendations_by_country.values())
)

# Load only candidates confirmed by your review flow.
approved_candidates = load_approved_candidates('release-2025-03')
client.stripe.optim_apply_prices(
    'price_1Abc123',
    approved_candidates,
)
```

FairX currently assigns BGN to Bulgaria and HRK to Croatia. Stripe has
retired both currencies. Convert raises `StripeInvalidPriceError` for these
currencies in checkout and price updates. Optim raises `OptimInvalidPriceError`
when you preview Stripe prices, publish a batch, or create a Checkout Session.
If a batch includes either market, the SDK rejects the whole batch.

Optim reads the Stripe Price before publishing a batch. An archived Price
raises `OptimInvalidPriceError`. If the approved default-currency amount
differs from the active Price, Optim raises
`OptimPriceReplacementRequiredError`. Create a replacement Price and
switch to its ID when you are ready. A matching default amount is included
in FairX history. Stripe receives only the additional currency options.

Each confirmed publication records the approved charge for each country at
the time Stripe confirmed it. Two releases can set the same price. Recording
both preserves their order if an intervening price reaches FairX late.

If Stripe succeeds and writing history fails, `client.stripe.optim_apply_prices`
raises `fairx.exceptions.OptimPublicationHistoryError`. Save
`error.publication.model_dump_json()` with the release. To use a separate
history worker, call `client.stripe.optim_publish_prices` and save the receipt it
returns. The worker needs only FairX credentials.

```python
from fairx import OptimPricePublication

publication = OptimPricePublication.model_validate_json(saved_receipt)
client.optim.record_published_prices(publication)
```

Run one history job per receipt at a time. A retry looks up observations at
the original publication time, including when FairX committed a write but
the response was lost. It makes no Stripe request.

`client.stripe.optim_create_checkout_session` creates a one-time Stripe Checkout Session priced by FairX for one customer country (two- or three-letter code). Keep your own Stripe-to-FairX product mapping, load it into a `ProductMapping` once, and turn the Stripe product IDs from the checkout request into a validated `CheckoutCart` with `build_checkout_cart`. Repeated IDs add quantity. FairX builds the line items, so do not pass `line_items`, `currency` or `unit_amount`.

```python
from fairx import ProductMapping, build_checkout_cart

mapping = ProductMapping(stripe_to_fairx={'prod_ABC': '<fairx-product-id>'})
cart = build_checkout_cart('DEU', ['prod_ABC', 'prod_ABC'], mapping)

# Use an attempt ID stored with the order before the first request.
session = client.stripe.optim_create_checkout_session(
    cart,
    mode='payment',
    idempotency_key=checkout_attempt_id,
    success_url='https://example.com/success',
)
```

Both checkout helpers accept an optional `idempotency_key`. Reuse the order's
attempt ID when retrying after a timeout. Stripe requires the same session
parameters for that key, including the computed prices. If a price has changed,
reconcile the original attempt before starting another checkout with a new key.

For Stripe Connect, set `stripe_account` on your server to the connected
account authorised for that order. Keep API keys, account selection, and
request headers under server control. Both checkout helpers pass these options
directly to Stripe. FairX Optim receives the FairX product ID and country code
for each recommendation.

A cart holds 1 to 100 items, the Stripe limit for `payment` mode. The SDK reads the current recommendation for each distinct FairX product (one request each) and creates the session only after all of them succeed. A Stripe product missing from the mapping raises `OptimInvalidCheckoutError`. A missing recommendation raises `OptimRecommendationNotFoundError` and no session is created. Only `mode='payment'` is supported.

#### With explicit policy and strategy

```python
client.stripe.update_multicurrency_prices(
    price_id='price_1Abc123',
    new_amount=29.99,
    source_country='USA',
    target_countries={'DEU', 'FRA', 'JPN', 'CAN', 'ECU'},
    same_currency_policy='reprice_source_target_only',   # reprice USD via ECU's FairX rate
    currency_resolution_strategy='population_weighted_mean',  # default
)
```

### Zero-decimal currencies

Stripe requires amounts for zero-decimal currencies (JPY, KRW, etc.) to be passed as whole units rather than cents. The SDK handles this automatically; pass `new_amount` as the face value in all cases.

### Optional Stripe dependency

FairX imports its Stripe adapter at startup when Stripe is installed.
If you supply a Stripe key to `Client` or set `STRIPE_API_KEY` and the
adapter cannot load, `Client` warns you to install `fairx[stripe]`.
A core-only client exposes Convert and Optim. With the Stripe extra installed,
`client.stripe.optim_preview_prices` can calculate a preview locally.
Supplying a Stripe key enables the checkout, product, and price publication
operations under `client.stripe`. The FairX history worker needs only
`client.optim.record_published_prices` and a FairX key.

---

## Quick start

Install `fairx[stripe]` and set both keys as described under
[Configuration](#configuration). Replace `price_xxx` with your test Price ID.

```python
from fairx import Client

client = Client()

client.stripe.update_multicurrency_prices(
    price_id='price_xxx',
    new_amount=10.00,
    source_country='USA',
    target_countries={'DEU', 'FRA', 'JPN', 'CAN'},
    same_currency_policy='preserve_source',      # default; home price never moves
    currency_resolution_strategy='population_weighted_mean',  # default
)
```
