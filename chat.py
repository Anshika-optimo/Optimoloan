#!/usr/bin/env python3
"""
LOS Query Agent - Interactive Chat Mode

Multi-turn conversation with session persistence.
Automatically discovers schema on startup.

Usage:
    python chat.py
"""

import sys
import asyncio
from claude_agent_sdk import run_agent_loop
from agent_config import create_agent_options


class ChatSession:
    """Manages an interactive chat session with the LOS agent."""

    def __init__(self):
        self.messages = []
        self.options = create_agent_options()
        self.schema_discovered = False

    async def initialize(self):
        """Initialize session by discovering schema."""
        print("=" * 80)
        print("LOS Query Agent - Interactive Chat Mode")
        print("=" * 80)
        print()
        print("Initializing... discovering database schema...")
        print()

        # Automatically discover schema at startup
        initial_message = {
            "role": "user",
            "content": "Please discover the database schema using discover_schema tool. Summarize what tables are available."
        }

        self.messages.append(initial_message)

        # Run discovery
        async for event in run_agent_loop(
            messages=self.messages,
            options=self.options
        ):
            if event.get("type") == "text":
                print(event["text"], end="", flush=True)
            elif event.get("type") == "tool_use":
                tool_name = event.get("name", "unknown")
                if tool_name == "mcp__los_db__discover_schema":
                    print("[Discovering schema...]", flush=True)

        # Add assistant response to messages
        # (In production, you'd capture the full response)
        self.schema_discovered = True

        print("\n")
        print("=" * 80)
        print("Schema discovered! You can now ask questions about the LOS database.")
        print("Type 'exit', 'quit', or 'q' to end the session.")
        print("=" * 80)
        print()

    async def chat_loop(self):
        """Main interactive chat loop."""

        while True:
            # Get user input
            try:
                user_input = input("\nYou: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\nGoodbye!")
                break

            # Check for exit commands
            if user_input.lower() in ['exit', 'quit', 'q', '']:
                print("\nGoodbye!")
                break

            # Add user message
            user_message = {
                "role": "user",
                "content": user_input
            }
            self.messages.append(user_message)

            # Get agent response
            print("\nAssistant: ", end="", flush=True)

            assistant_response = []

            async for event in run_agent_loop(
                messages=self.messages,
                options=self.options
            ):
                if event.get("type") == "text":
                    text = event["text"]
                    print(text, end="", flush=True)
                    assistant_response.append(text)
                elif event.get("type") == "tool_use":
                    tool_name = event.get("name", "unknown")
                    print(f"\n[Using tool: {tool_name}]", flush=True)
                elif event.get("type") == "error":
                    error = event.get("error", "Unknown error")
                    print(f"\n\nError: {error}", file=sys.stderr)

            # Add assistant response to conversation history
            # (In production, capture the full structured response)
            if assistant_response:
                self.messages.append({
                    "role": "assistant",
                    "content": "".join(assistant_response)
                })

            print()  # New line after response

    async def run(self):
        """Run the chat session."""
        await self.initialize()
        await self.chat_loop()


async def main():
    """Main entry point for interactive chat mode."""
    session = ChatSession()
    await session.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nSession interrupted. Goodbye!")
        sys.exit(0)
