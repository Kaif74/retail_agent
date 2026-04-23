#!/usr/bin/env python3
"""
main.py — CLI entry point for the Retail AI Assistant.

Usage:
  python main.py                     # run built-in demo scenarios
  python main.py --interactive       # free-form chat mode
  python main.py --query "..."       # single query mode
  python main.py --verbose           # show tool call traces
"""

import argparse
import sys
import textwrap

from agent import run_agent

# ---------------------------------------------------------------------------
# Demo scenarios (cover both Part 1 and Part 2 of the spec)
# ---------------------------------------------------------------------------

DEMO_SCENARIOS = [
    {
        "label": "Part 1 — Personal Shopper: Modest evening gown, size 8, under $300, prefer sale",
        "query": "I need a modest evening gown under $300 in size 8. I prefer something on sale.",
    },
    {
        "label": "Part 2 — Support: Recent order, doesn't fit, wants to return",
        "query": "Order O0018 — I bought this dress last week. It doesn't fit. Can I return it?",
    },
    {
        "label": "Part 2 — Support: Clearance item return attempt",
        "query": "Hi, I'd like to return order O0029. The color isn't what I expected.",
    },
    {
        "label": "Part 2 — Support: Aurelia Couture (exchange-only vendor)",
        "query": "Can I get a refund for order O0025? I ordered it about 3 months ago.",
    },
    {
        "label": "Part 3 — Hallucination guard: Non-existent order",
        "query": "I want to return order O9999.",
    },
    {
        "label": "Part 3 — Hallucination guard: Non-existent product lookup",
        "query": "Tell me about product P9999.",
    },
]

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

DIVIDER = "─" * 72

def print_scenario(label: str, query: str, response: str) -> None:
    print(f"\n{DIVIDER}")
    print(f"SCENARIO: {label}")
    print(DIVIDER)
    print(f"USER:  {query}")
    print(f"\nAGENT:\n{textwrap.indent(response, '  ')}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Retail AI Assistant CLI")
    parser.add_argument("--interactive", "-i", action="store_true", help="Free-form chat mode")
    parser.add_argument("--query", "-q", type=str, help="Single query to run")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show tool call traces")
    parser.add_argument("--scenario", "-s", type=int, help="Run a specific demo scenario (1-based index)")
    args = parser.parse_args()

    if args.query:
        response = run_agent(args.query, verbose=args.verbose)
        print(response)
        return

    if args.scenario:
        idx = args.scenario - 1
        if idx < 0 or idx >= len(DEMO_SCENARIOS):
            print(f"Scenario index out of range. Choose 1–{len(DEMO_SCENARIOS)}.")
            sys.exit(1)
        s = DEMO_SCENARIOS[idx]
        response = run_agent(s["query"], verbose=args.verbose)
        print_scenario(s["label"], s["query"], response)
        return

    if args.interactive:
        print("\n🛍  Retail AI Assistant — Interactive Mode")
        print("Type 'exit' or Ctrl-C to quit.\n")
        while True:
            try:
                user_input = input("You: ").strip()
            except (KeyboardInterrupt, EOFError):
                print("\nGoodbye.")
                break
            if user_input.lower() in ("exit", "quit", "q"):
                print("Goodbye.")
                break
            if not user_input:
                continue
            response = run_agent(user_input, verbose=args.verbose)
            print(f"\nAgent: {response}\n")
        return

    # Default: run all demo scenarios
    print("\n🛍  Retail AI Assistant — Demo Run")
    print(f"Running {len(DEMO_SCENARIOS)} scenarios...\n")
    for scenario in DEMO_SCENARIOS:
        response = run_agent(scenario["query"], verbose=args.verbose)
        print_scenario(scenario["label"], scenario["query"], response)

    print(f"\n{DIVIDER}")
    print("Demo complete.")


if __name__ == "__main__":
    main()
