# Retail AI Assistant

A small agentic retail assistant for a fashion boutique. It supports two user intents in a single loop:

- personal shopping and product discovery
- customer support for orders, returns, and exchanges

The runtime uses the `mistralai` Python SDK, grounded CSV data, and deterministic Python tools for policy decisions.

## What It Does

- Searches a 100-item product catalog using structured filters like `tags`, `size`, `price`, and sale status
- Looks up real order records from a 100-row order dataset
- Applies return-policy logic in Python instead of letting the model invent policy outcomes
- Runs demo scenarios, single-query mode, and interactive CLI chat

## Project Structure

| File | Purpose |
|---|---|
| `main.py` | CLI entry point, scenario runner, and interactive mode |
| `agent.py` | Mistral-powered agent loop, `.env` loading, and tool-call orchestration |
| `tools.py` | Product search, order lookup, return evaluation, and tool schema definitions |
| `orders.csv` | Order dataset used by support flows |
| `product_inventory.csv` | Product catalog used by shopping flows |
| `policy.txt` | Runtime source for the store policy text shown to the model |
| `ARCHITECTURE.md` | Implementation notes and design rationale |

## Setup

1. Install dependencies:

```bash
pip install mistralai
```

2. Create a `.env` file in the project root:

```env
MISTRAL_API_KEY=your_api_key_here
```

`agent.py` loads `.env` automatically and keeps shell-defined environment variables higher priority than values from the file.

## Usage

```bash
# Run all 6 demo scenarios
python main.py

# Run a specific demo scenario (1-6)
python main.py --scenario 1

# Single query
python main.py --query "I need a modest evening gown under $300 in size 8"

# Interactive mode
python main.py --interactive

# Show tool-call traces
python main.py --verbose
```

## Current Implementation Notes

- The model call uses `client.chat.complete(...)` from the Mistral SDK.
- `agent.py` converts the internal tool schemas into Mistral's `type=function` tool format before each run.
- The agent is stateless across CLI turns. Each `run_agent()` call starts with a fresh message list.
- Return-policy decisions depend on the fixed `TODAY = date(2026, 2, 20)` value in `tools.py`, which makes demo results deterministic.
- The runtime policy prompt text is loaded from `policy.txt` through `tools.py`, so editing that file changes what the model sees on the next run.
- The return decision logic in `evaluate_return()` is still deterministic Python code, so policy text changes and rule code should be kept in sync.

## Architecture

See `ARCHITECTURE.md` for the current design and flow.
