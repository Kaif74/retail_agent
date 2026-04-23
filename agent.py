"""
agent.py — Agentic loop that drives the retail assistant.

The agent receives a user message, decides which tools to call (if any),
executes them against real data, and feeds results back to the model until
it produces a final text response with no remaining tool calls.
"""

import json
import os
from pathlib import Path
from mistralai.client import Mistral

from tools import TOOL_SCHEMAS, TOOL_FUNCTIONS, POLICY_TEXT, TODAY

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = f"""You are a retail AI assistant for a fashion boutique. You have two modes:

1. PERSONAL SHOPPER — Help customers find the right product.
2. CUSTOMER SUPPORT — Handle returns, exchanges, and order questions.

Today's date is {TODAY.isoformat()}.

--- STORE POLICY ---
{POLICY_TEXT.strip()}
--- END POLICY ---

CRITICAL RULES — follow these without exception:
- NEVER fabricate product data, prices, stock, or order history.
- ALWAYS call the appropriate tool before mentioning any product or order detail.
- For product recommendations: call search_products first. Justify each recommendation against the customer's stated constraints.
- For return requests: call get_order first, then evaluate_return. Do not reason about policy yourself — use the evaluate_return tool to get the authoritative decision.
- If a tool returns an error (e.g. order not found), tell the customer clearly and stop. Do not guess or invent an alternative.
- When recommending products, explain WHY each product fits — reference price, size stock, tags, sale status, and bestseller score explicitly.
- Be warm and professional, but grounded: never promise something the data doesn't support.
"""

MISTRAL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
        },
    }
    for tool in TOOL_SCHEMAS
]


def _load_env_file(env_path: Path | None = None) -> None:
    """
    Load key=value pairs from a local .env file into os.environ without
    overwriting variables that are already set in the shell.
    """
    path = env_path or Path(__file__).with_name(".env")
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")

        if key and key not in os.environ:
            os.environ[key] = value


def _get_api_key() -> str:
    """
    Load environment variables from .env and return the configured Mistral API
    key. Raises a clear error if the key is missing.
    """
    _load_env_file()

    api_key = os.getenv("MISTRAL_API_KEY")
    if api_key:
        return api_key

    raise RuntimeError(
        "Missing MISTRAL_API_KEY. Add it to your environment or create a .env "
        "file in the project root with MISTRAL_API_KEY=your_key."
    )

# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

def run_agent(user_message: str, verbose: bool = False) -> str:
    """
    Run the agentic loop for a single user turn.
    Returns the final assistant response as a string.
    """
    client = Mistral(api_key=_get_api_key())
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    MAX_ITERATIONS = 10  # safety cap to prevent infinite loops

    for iteration in range(MAX_ITERATIONS):
        response = client.chat.complete(
            model="mistral-small-2603",
            max_tokens=2048,
            tools=MISTRAL_TOOLS,
            messages=messages,
        )

        choice = response.choices[0]
        message = choice.message
        tool_calls = message.tool_calls or []
        text = _extract_text_content(message.content)

        if verbose:
            print(f"\n[iteration {iteration + 1}] stop_reason={choice.finish_reason}")

        # ---- If no tool calls, we have the final answer ----
        if not tool_calls:
            return text

        # ---- Execute each tool and collect results ----
        if verbose:
            for tc in tool_calls:
                print(f"  -> tool: {tc.function.name}({tc.function.arguments})")

        messages.append(
            {
                "role": "assistant",
                "content": message.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": tc.type,
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            tool_name = tc.function.name
            tool_args = _parse_tool_arguments(tc.function.arguments)
            tool_fn = TOOL_FUNCTIONS.get(tool_name)
            if tool_fn is None:
                result = {"error": f"Unknown tool: {tool_name}"}
            else:
                try:
                    result = tool_fn(tool_args)
                except Exception as e:
                    result = {"error": f"Tool execution failed: {str(e)}"}

            if verbose:
                print(f"  <- result: {json.dumps(result, indent=2)[:300]}...")

            messages.append(
                {
                    "role": "tool",
                    "name": tool_name,
                    "tool_call_id": tc.id,
                    "content": json.dumps(result),
                }
            )

    return "[Agent reached iteration limit without a final response.]"


def _extract_text_content(content: object) -> str:
    """Normalize Mistral response content into a plain string."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if text:
                    parts.append(text)
        return "\n".join(parts).strip()
    return ""


def _parse_tool_arguments(arguments: object) -> dict:
    """Tool arguments may arrive as a JSON string or an already parsed dict."""
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid tool arguments JSON: {arguments}") from exc
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Unsupported tool arguments payload: {arguments!r}")
