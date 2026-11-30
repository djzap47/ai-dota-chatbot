"""
Local CLI Chatbot for AI Dota 2 Tracker.
Uses the same live tool-calling Gemini coach and multi-turn memory as the web chat.
Usage:
    python bot.py
"""
import asyncio
from typing import List, Dict
from app.services.chatbot import get_chat_response


async def chat_loop():
    history: List[Dict[str, str]] = []
    print("=" * 60)
    print("AI Dota 2 Tracker - Interactive Immortal Coach CLI")
    print("Ask builds, skills/talents, 5v5 draft picks, or paste a Match ID.")
    print("Commands: 'clear' to reset memory, 'exit' / 'quit' to stop.")
    print("=" * 60 + "\n")

    while True:
        try:
            user_input = input("You: ").strip()
            if user_input.lower() in ["exit", "quit"]:
                print("Goodbye!")
                break
            if user_input.lower() == "clear":
                history.clear()
                print("Conversation history cleared.\n")
                continue
            if not user_input:
                continue

            print("Coach is analyzing live Immortal data...\n")
            reply = await get_chat_response(user_input, history=history)
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": reply})
            history[:] = history[-12:]
            print("-" * 60)
            print(f"Bot:\n{reply}")
            print("-" * 60 + "\n")
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            break
        except Exception as e:
            print(f"\nAn error occurred: {e}\n")


if __name__ == "__main__":
    asyncio.run(chat_loop())
