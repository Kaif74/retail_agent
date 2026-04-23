# Retail AI Assistant Architecture

## Overview

The application is a single-turn agent loop built around three layers:

1. a Mistral chat model that decides when to answer directly versus when to call tools
2. a deterministic Python tool layer for product lookup, order lookup, and return-policy evaluation
3. CSV-backed data loaded into memory at import time

Each call to `run_agent()` is self-contained. There is no conversation memory shared across separate CLI requests.

## Runtime Flow

The current implementation in `agent.py` works like this:

```text
User input
  -> main.py selects a mode (scenario, single query, or interactive)
  -> run_agent(user_message)
  -> agent.py loads MISTRAL_API_KEY from environment or .env
  -> agent.py sends system + user messages to Mistral chat.complete(...)
  -> model may return tool_calls
  -> Python executes tool functions from tools.py
  -> tool outputs are appended as role="tool" messages
  -> model receives tool results and produces the final answer
```

The loop has a hard cap of 10 iterations to prevent runaway tool-calling cycles.

## Core Files

### `main.py`

`main.py` is a thin CLI wrapper. It exposes:

- full demo mode across six built-in scenarios
- `--scenario` for a single scenario
- `--query` for one-off requests
- `--interactive` for repeated terminal prompts
- `--verbose` for tool-call tracing

It does not manage state beyond the current command invocation.

### `agent.py`

`agent.py` contains the agentic control loop and provider integration.

Key responsibilities:

- builds the system prompt using `POLICY_TEXT` and `TODAY` from `tools.py`
- loads `.env` values without overwriting existing shell variables
- validates that `MISTRAL_API_KEY` is available
- adapts internal tool schemas into Mistral's expected `type: "function"` format
- normalizes model output text
- parses tool arguments when they arrive as JSON strings
- appends assistant and tool messages in the format expected by the Mistral SDK

The implementation now uses:

```python
client.chat.complete(...)
```


### `tools.py`

`tools.py` is the grounded execution layer. It owns:

- CSV loading
- policy text loaded from `policy.txt` for the prompt
- the fixed system date used for deterministic return calculations
- the callable tool functions
- the internal tool schemas and tool dispatch map

The model never reads raw CSV files directly. It only receives structured dictionaries returned by tool functions.

## Data Layer

Two CSV files are loaded once when `tools.py` is imported:

- `product_inventory.csv` with 100 product rows
- `orders.csv` with 100 order rows

During load:

- prices are converted to `float`
- booleans like `is_sale` and `is_clearance` are normalized from strings
- `bestseller_score` is converted to `int`
- `sizes_available` is split into a list
- `stock_per_size` is parsed from a serialized Python dictionary

The parsed datasets are stored in module-level dictionaries:

- `PRODUCTS`
- `ORDERS`

This keeps tool calls fast, but it also means the process does not reflect changes made to the CSV files until the program is restarted.

## Tool Layer

There are four tools exposed to the model.

### `search_products(filters)`

Searches the product catalog with optional filters:

- `tags`
- `max_price`
- `min_price`
- `size`
- `is_sale`
- `is_clearance`
- `vendor`
- `sort_by`
- `limit`

Important behavior:

- tag filtering requires all provided tags to match
- size filtering only returns products with stock greater than zero for that size
- default sorting is by `bestseller_score`

The response is intentionally summarized through `_product_summary()` so the model receives only the fields it needs for grounded recommendations.

### `get_product(product_id)`

Fetches one product by ID and returns the same summary shape used by search results.

If the product does not exist, the tool returns a structured error dictionary instead of raising.

### `get_order(order_id)`

Fetches one order and enriches it with a product snapshot. This is the first tool the prompt instructs the model to call for support and return-related requests.

If the order does not exist, the tool returns an error dictionary immediately.

### `evaluate_return(order_id)`

This is the deterministic policy engine. It converts an order ID into an eligibility decision and a reason string.

Rule priority is:

1. clearance items are always denied
2. `Aurelia Couture` is exchange-only and still constrained by a time window
3. `Nocturne` gets a 21-day return window
4. sale items are store-credit-only within 7 days
5. normal items get a full refund within 14 days

The function returns a structured payload containing:

- `eligible`
- `outcome`
- `reason`
- `days_since_order`
- `policy_applied`

This keeps policy enforcement outside the language model.

## Tool Schema Translation

The internal schema definitions in `tools.py` use this structure:

```python
{
    "name": "...",
    "description": "...",
    "input_schema": {...}
}
```

`agent.py` converts them into the Mistral-compatible tool format:

```python
{
    "type": "function",
    "function": {
        "name": "...",
        "description": "...",
        "parameters": {...}
    }
}
```

This translation layer exists because the project previously used a different provider shape.

## Prompt and Guardrails

The system prompt defines two operating modes:

- personal shopper
- customer support

It also embeds the return policy and several strict operating rules, including:

- never fabricate product or order details
- always call tools before mentioning concrete product or order data
- call `search_products` before recommendations
- call `get_order` and `evaluate_return` for returns
- surface tool errors clearly instead of guessing

The prompt is helpful, but the stronger hallucination defense comes from architecture:

- the model does not have direct access to the datasets
- policy decisions are computed in Python
- failed lookups return explicit structured errors

## Environment and Configuration

`agent.py` includes a small `.env` loader instead of depending on `python-dotenv`.

Behavior:

- loads `.env` from the project root
- ignores blank lines and comments
- does not overwrite environment variables already defined in the shell
- raises a clear `RuntimeError` if `MISTRAL_API_KEY` is missing

This keeps local setup simple while still supporting normal environment-variable workflows.

## Determinism and Limitations

The current implementation intentionally favors predictability over completeness.

Current constraints:

- no multi-turn memory across separate calls to `run_agent()`
- no live inventory or order refresh after startup
- no external database
- no test suite in the repository yet
- `policy.txt` updates the prompt text, but `evaluate_return()` still hardcodes the executable policy rules
- return decisions depend on a fixed reference date, `2026-02-20`

The fixed `TODAY` value is useful for demos because scenario outputs stay stable over time.

## Extension Points

The cleanest ways to extend the system are:

1. add a new deterministic tool in `tools.py`
2. register it in `TOOL_FUNCTIONS`
3. add its schema to `TOOL_SCHEMAS`
4. update the system prompt if the model should prefer the new tool in a specific situation

Examples of natural extensions:

- exchange eligibility with live stock reservation
- shipment tracking tools
- customer-profile lookup
- richer product filtering such as color or occasion extraction
- automated tests for the return policy engine
