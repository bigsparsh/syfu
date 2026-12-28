"""CLI entrypoint / LangGraph export for the SYFU agent.

The graph itself lives in ``syfu.agents.agent`` so the FastAPI app can import
it without any script side effects. ``langgraph.json`` points here for
``langgraph dev`` support, and ``python main.py`` keeps the old interactive
behaviour.
"""

import asyncio

from syfu.agents.agent import agent, new_prompt_id, run_agent
from syfu import memory
from syfu.core.db import init_db

__all__ = ["agent"]


async def _main() -> None:
    prompt_id = new_prompt_id()
    init_db()
    memory.initialize()
    reply = await run_agent(input("Enter your query: "), prompt_id)
    print(f"\\n[prompt_id] {prompt_id}\\n")
    print(reply)


if __name__ == "__main__":
    asyncio.run(_main())
