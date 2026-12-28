import asyncio
import json

from background.utils.log import acknowledge, get_log_data


async def process_batch():
    logs, position = get_log_data()
    if logs:
        from langchain.messages import HumanMessage
        from background.graph import agent

        await agent.ainvoke({"messages": [HumanMessage(content=json.dumps(logs))]})
    acknowledge(position)


def main():
    asyncio.run(process_batch())
