"""CLI entrypoint / LangGraph export for the SYFU agent.

The graph itself lives in ``syfu.agents.agent`` so the FastAPI app can import
it without any script side effects. ``langgraph.json`` points here for
``langgraph dev`` support, and ``python main.py`` keeps the old interactive
behaviour.
"""

import asyncio

from syfu.agents.agent import agent, new_prompt_id

__all__ = ["agent"]


async def _main() -> None:
    prompt_id = new_prompt_id()
    messages = [{"role": "user", "content": input("Enter your query: ")}]

    result = await agent.ainvoke(
        {
            "messages": [("user", messages[0]["content"])],
            "prompt_id": prompt_id,
        },
        config={"configurable": {"thread_id": prompt_id}},
    )

    print(f"\n[prompt_id] {prompt_id}\n")
    print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(_main())
