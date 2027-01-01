"""Single inference, no tool execution or file access."""
import json

from langchain.messages import HumanMessage, SystemMessage
from background.llm import build_model
from background.prompts import system_prompt


async def summarize(counts):
    response = await build_model().ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=json.dumps(counts, sort_keys=True)),
    ])
    if response.tool_calls or response.invalid_tool_calls:
        raise ValueError("Unexpected tool request")
    return response.text
