"""
tools.py — Grounded data retrieval and rule-based reasoning tools.

Each function is the single source of truth for its domain. The agent calls
these; it never fabricates product or order data on its own.
"""

import ast
import json
import csv
from datetime import date, datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

DATA_DIR = Path(__file__).parent
POLICY_FILE = DATA_DIR / "policy.txt"


def _load_policy_text() -> str:
    """Load the store policy from disk so policy.txt is the runtime source."""
    try:
        policy_text = POLICY_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise RuntimeError(f"Missing policy file: {POLICY_FILE}") from exc

    if not policy_text:
        raise RuntimeError(f"Policy file is empty: {POLICY_FILE}")

    return policy_text

def _load_products() -> dict[str, dict]:
    products = {}
    with open(DATA_DIR / "product_inventory.csv", newline="") as f:
        for row in csv.DictReader(f):
            pid = row["product_id"]
            row["price"] = float(row["price"])
            row["compare_at_price"] = float(row["compare_at_price"])
            row["is_sale"] = row["is_sale"].strip().lower() == "true"
            row["is_clearance"] = row["is_clearance"].strip().lower() == "true"
            row["bestseller_score"] = int(row["bestseller_score"])
            row["tags"] = [t.strip() for t in row["tags"].split(",")]
            row["sizes_available"] = [s.strip() for s in row["sizes_available"].split("|")]
            # stock_per_size is stored as a Python dict literal
            try:
                row["stock_per_size"] = ast.literal_eval(row["stock_per_size"])
            except Exception:
                row["stock_per_size"] = {}
            products[pid] = row
    return products

def _load_orders() -> dict[str, dict]:
    orders = {}
    with open(DATA_DIR / "orders.csv", newline="") as f:
        for row in csv.DictReader(f):
            oid = row["order_id"]
            row["price_paid"] = float(row["price_paid"])
            orders[oid] = row
    return orders

PRODUCTS = _load_products()
ORDERS = _load_orders()
POLICY_TEXT = _load_policy_text()

TODAY = date(2026, 2, 20)   # system reference date

# ---------------------------------------------------------------------------
# Tool: search_products
# ---------------------------------------------------------------------------

def search_products(filters: dict) -> dict:
    """
    Filter the product catalog. All filter keys are optional.

    Accepted keys:
      tags         (list[str])  — product must have ALL listed tags
      max_price    (float)
      min_price    (float)
      size         (str)        — size must be in stock (stock > 0)
      is_sale      (bool)
      is_clearance (bool)
      vendor       (str)
      sort_by      (str)        — "price_asc" | "price_desc" | "bestseller" (default)
      limit        (int)        — max results to return (default 5)
    """
    results = list(PRODUCTS.values())

    tags = filters.get("tags", [])
    if tags:
        results = [p for p in results if all(t.lower() in p["tags"] for t in tags)]

    if "max_price" in filters:
        results = [p for p in results if p["price"] <= float(filters["max_price"])]

    if "min_price" in filters:
        results = [p for p in results if p["price"] >= float(filters["min_price"])]

    if "is_sale" in filters:
        results = [p for p in results if p["is_sale"] == bool(filters["is_sale"])]

    if "is_clearance" in filters:
        results = [p for p in results if p["is_clearance"] == bool(filters["is_clearance"])]

    if "vendor" in filters:
        results = [p for p in results if p["vendor"].lower() == filters["vendor"].lower()]

    size = filters.get("size")
    if size:
        size = str(size)
        results = [
            p for p in results
            if size in p["sizes_available"]
            and int(p["stock_per_size"].get(size, 0)) > 0
        ]

    sort_by = filters.get("sort_by", "bestseller")
    if sort_by == "price_asc":
        results.sort(key=lambda p: p["price"])
    elif sort_by == "price_desc":
        results.sort(key=lambda p: p["price"], reverse=True)
    else:
        results.sort(key=lambda p: p["bestseller_score"], reverse=True)

    limit = int(filters.get("limit", 5))
    results = results[:limit]

    if not results:
        return {"found": 0, "products": [], "note": "No products matched the given filters."}

    return {
        "found": len(results),
        "products": [_product_summary(p) for p in results]
    }


def _product_summary(p: dict) -> dict:
    """Return a concise dict the agent can reason about."""
    return {
        "product_id": p["product_id"],
        "title": p["title"],
        "vendor": p["vendor"],
        "price": p["price"],
        "compare_at_price": p["compare_at_price"],
        "tags": p["tags"],
        "is_sale": p["is_sale"],
        "is_clearance": p["is_clearance"],
        "bestseller_score": p["bestseller_score"],
        "sizes_available": p["sizes_available"],
        "stock_per_size": p["stock_per_size"],
    }


# ---------------------------------------------------------------------------
# Tool: get_product
# ---------------------------------------------------------------------------

def get_product(product_id: str) -> dict:
    """Return full product details, or an error dict if not found."""
    p = PRODUCTS.get(product_id.strip().upper())
    if not p:
        return {"error": f"Product '{product_id}' not found in inventory."}
    return _product_summary(p)


# ---------------------------------------------------------------------------
# Tool: get_order
# ---------------------------------------------------------------------------

def get_order(order_id: str) -> dict:
    """Return order details enriched with product snapshot, or error dict."""
    o = ORDERS.get(order_id.strip().upper())
    if not o:
        return {"error": f"Order '{order_id}' not found. Cannot proceed without a valid order."}

    product = PRODUCTS.get(o["product_id"])
    product_info = _product_summary(product) if product else {"error": "Product record missing"}

    return {
        "order_id": o["order_id"],
        "order_date": o["order_date"],
        "product_id": o["product_id"],
        "size": o["size"],
        "price_paid": o["price_paid"],
        "customer_id": o["customer_id"],
        "product": product_info,
    }


# ---------------------------------------------------------------------------
# Tool: evaluate_return
# ---------------------------------------------------------------------------

def evaluate_return(order_id: str) -> dict:
    """
    Apply return policy rules to an order and return a structured decision.

    Returns a dict with:
      eligible     (bool)
      outcome      (str)   — "full_refund" | "store_credit" | "exchange_only" | "denied"
      reason       (str)   — plain-language explanation
      days_since_order (int)
      policy_applied   (str)
    """
    order = ORDERS.get(order_id.strip().upper())
    if not order:
        return {
            "error": f"Order '{order_id}' not found. Cannot evaluate return.",
            "eligible": False,
            "outcome": "denied",
        }

    product_id = order["product_id"]
    product = PRODUCTS.get(product_id)
    if not product:
        return {
            "error": f"Product '{product_id}' for order '{order_id}' not found in inventory.",
            "eligible": False,
            "outcome": "denied",
        }

    order_date = datetime.strptime(order["order_date"], "%Y-%m-%d").date()
    days_elapsed = (TODAY - order_date).days

    vendor = product["vendor"]
    is_clearance = product["is_clearance"]
    is_sale = product["is_sale"]

    # --- Rule evaluation (order matters: more specific rules first) ---

    if is_clearance:
        return {
            "eligible": False,
            "outcome": "denied",
            "reason": (
                "This is a clearance item. Per policy, clearance items are final sale "
                "and are not eligible for return or exchange under any circumstances."
            ),
            "days_since_order": days_elapsed,
            "policy_applied": "Clearance: Final Sale",
        }

    if vendor == "Aurelia Couture":
        # Exchanges only, no refunds. Still subject to time window.
        # Policy doesn't specify a window for Aurelia Couture explicitly;
        # we apply the base window (14 days for normal, 7 for sale) for timing.
        base_window = 7 if is_sale else 14
        if days_elapsed > base_window:
            return {
                "eligible": False,
                "outcome": "denied",
                "reason": (
                    f"Aurelia Couture items are exchange-only (no refunds). "
                    f"However, the {base_window}-day exchange window has also expired "
                    f"({days_elapsed} days since order)."
                ),
                "days_since_order": days_elapsed,
                "policy_applied": "Vendor Exception: Aurelia Couture (exchange-only) + time window expired",
            }
        return {
            "eligible": True,
            "outcome": "exchange_only",
            "reason": (
                f"Aurelia Couture items are exchange-only — no cash refunds. "
                f"You may request a size exchange if stock is available. "
                f"Order placed {days_elapsed} day(s) ago, within the {base_window}-day window."
            ),
            "days_since_order": days_elapsed,
            "policy_applied": "Vendor Exception: Aurelia Couture — exchange only",
        }

    if vendor == "Nocturne":
        window = 21
        if days_elapsed > window:
            return {
                "eligible": False,
                "outcome": "denied",
                "reason": (
                    f"Nocturne has an extended 21-day return window, but {days_elapsed} days "
                    f"have elapsed since the order date. The window has closed."
                ),
                "days_since_order": days_elapsed,
                "policy_applied": "Vendor Exception: Nocturne (21-day window) — expired",
            }
        outcome = "store_credit" if is_sale else "full_refund"
        return {
            "eligible": True,
            "outcome": outcome,
            "reason": (
                f"Nocturne has an extended 21-day return window. "
                f"Order is {days_elapsed} day(s) old — within window. "
                f"{'Sale item: store credit only.' if is_sale else 'Full refund applies.'}"
            ),
            "days_since_order": days_elapsed,
            "policy_applied": "Vendor Exception: Nocturne — 21-day extended window",
        }

    if is_sale:
        window = 7
        if days_elapsed > window:
            return {
                "eligible": False,
                "outcome": "denied",
                "reason": (
                    f"Sale items must be returned within 7 days. "
                    f"This order is {days_elapsed} days old — the window has closed."
                ),
                "days_since_order": days_elapsed,
                "policy_applied": "Sale Item: 7-day window — expired",
            }
        return {
            "eligible": True,
            "outcome": "store_credit",
            "reason": (
                f"Sale item returned within the 7-day window ({days_elapsed} days elapsed). "
                f"Store credit will be issued — cash refunds are not available for sale items."
            ),
            "days_since_order": days_elapsed,
            "policy_applied": "Sale Item: 7-day window, store credit only",
        }

    # Normal item
    window = 14
    if days_elapsed > window:
        return {
            "eligible": False,
            "outcome": "denied",
            "reason": (
                f"Normal items must be returned within 14 days. "
                f"This order is {days_elapsed} days old — the return window has closed."
            ),
            "days_since_order": days_elapsed,
            "policy_applied": "Normal Item: 14-day window — expired",
        }
    return {
        "eligible": True,
        "outcome": "full_refund",
        "reason": (
            f"Normal item within the 14-day return window ({days_elapsed} days elapsed). "
            f"Full refund is available."
        ),
        "days_since_order": days_elapsed,
        "policy_applied": "Normal Item: 14-day window, full refund",
    }


# ---------------------------------------------------------------------------
# Tool dispatch map (used by agent loop)
# ---------------------------------------------------------------------------

TOOL_FUNCTIONS = {
    "search_products": lambda args: search_products(args),
    "get_product": lambda args: get_product(args["product_id"]),
    "get_order": lambda args: get_order(args["order_id"]),
    "evaluate_return": lambda args: evaluate_return(args["order_id"]),
}

TOOL_SCHEMAS = [
    {
        "name": "search_products",
        "description": (
            "Search and filter the product catalog. Use this to find products matching "
            "customer constraints (size, price, tags like 'modest' or 'evening', sale status, etc.). "
            "Always call this before recommending products — never guess at inventory."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Product style tags to filter by. All must match. E.g. ['modest','evening']"
                },
                "max_price": {"type": "number", "description": "Maximum price in USD."},
                "min_price": {"type": "number", "description": "Minimum price in USD."},
                "size": {"type": "string", "description": "Size string, e.g. '8'. Only returns products with stock > 0 in this size."},
                "is_sale": {"type": "boolean", "description": "Filter to sale items only."},
                "is_clearance": {"type": "boolean", "description": "Filter to clearance items only."},
                "vendor": {"type": "string", "description": "Filter by vendor name (exact match, case-insensitive)."},
                "sort_by": {
                    "type": "string",
                    "enum": ["bestseller", "price_asc", "price_desc"],
                    "description": "Sort order. Defaults to bestseller."
                },
                "limit": {"type": "integer", "description": "Max results to return. Default 5."}
            },
        },
    },
    {
        "name": "get_product",
        "description": "Fetch full details for a single product by product_id. Use when you need stock, price, or vendor info for a specific product.",
        "input_schema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "The product ID, e.g. 'P0003'."}
            },
            "required": ["product_id"],
        },
    },
    {
        "name": "get_order",
        "description": "Retrieve an order record by order_id, including the associated product details. Always call this first for any support/return request before evaluating the return.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order ID, e.g. 'O1043'."}
            },
            "required": ["order_id"],
        },
    },
    {
        "name": "evaluate_return",
        "description": (
            "Apply the store's return policy to an order and get a structured eligibility decision. "
            "This tool handles all rule logic (clearance, sale, vendor exceptions, time windows). "
            "Do NOT reason about return eligibility yourself — always call this tool."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "The order ID to evaluate."}
            },
            "required": ["order_id"],
        },
    },
]
