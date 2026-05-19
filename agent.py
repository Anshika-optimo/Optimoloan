#!/usr/bin/env python3
"""
LOS Query Agent - Single Question Mode

Usage:
    python agent.py "Your question here"

Example:
    python agent.py "How many inquiries were created in March 2026?"
"""

import sys
import asyncio
from claude_agent_sdk import run_agent_loop
from agent_config import create_agent_options


async def main():
    """Main entry point for single-question mode."""

    # Check if question was provided
    if len(sys.argv) < 2:
        print("Usage: python agent.py \"Your question here\"")
        print("\nExample:")
        print('    python agent.py "How many inquiries were created in March 2026?"')
        sys.exit(1)

    # Get question from command line arguments
    question = " ".join(sys.argv[1:])

    print(f"Question: {question}\n")
    print("=" * 80)
    print()

    # Create agent options
    options = create_agent_options()

    # Run agent with the question
    async for event in run_agent_loop(
        messages=[{"role": "user", "content": question}],
        options=options
    ):
        # Stream response as it comes
        if event.get("type") == "text":
            print(event["text"], end="", flush=True)
        elif event.get("type") == "tool_use":
            tool_name = event.get("name", "unknown")
            print(f"\n\n[Using tool: {tool_name}]\n", flush=True)
        elif event.get("type") == "error":
            print(f"\n\nError: {event.get('error')}\n", file=sys.stderr)

    print("\n")


if __name__ == "__main__":
    # Run async main function
    asyncio.run(main())
