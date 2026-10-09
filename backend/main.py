from uuid import uuid4

from langchain_nvidia import NVIDIAEmbeddings
import os
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from langchain_chroma import Chroma
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleRateLimitError
from dotenv import load_dotenv
from pprint import pprint
from syfu.core.db import init_db

init_db()

load_dotenv()

soul = open("./test/info/soul.md", "r").read()
pprint(soul)

GEMINI_LITE_MODELS = [
    m.strip()
    for m in os.getenv(
        "SYFU_GEMINI_MODELS",
        "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-2.5-flash-lite",
    ).split(",")
    if m.strip()
]


def _build_llm(model: str):
    return ChatGoogleGenerativeAI(model=model)


llm = _build_llm(GEMINI_LITE_MODELS[0])

# llm = ChatGroq(
#     model="gemini-3.5-flash",
#     temperature=0,
# )

# llm = ChatOpenAI(
#     model="big-pickle",
#     openai_api_key=os.getenv("OPENCODE_API_KEY"),
#     openai_api_base="https://opencode.ai/zen/v1",
#     temperature=0
# )

embedding = NVIDIAEmbeddings(model="nvidia/nemotron-3-embed-1b")

pprint(llm.invoke(f"{soul}\nhelllo").content)

from syfu.tools.projects import *
from syfu.tools.tasks import *
from syfu.tools.timetable import *
from syfu.tools.web_research import *

tools = [
    # Tasks
    create_tasks,
    get_tasks,
    get_task_by_id,
    get_tasks_by_title,
    delete_tasks,
    complete_task,
    update_tasks,
    # Projects
    create_projects,
    get_projects,
    get_project_by_id,
    get_projects_by_title,
    delete_projects,
    update_projects,
    # Timetable
    create_timetables,
    get_timetables,
    get_timetable_by_id,
    delete_timetables,
    update_timetables,
    # Time Slots
    create_time_slots,
    get_time_slots,
    get_time_slot_by_id,
    get_time_slots_by_title,
    delete_time_slots,
    update_time_slots,
    # Research
    web_search,
    deep_search
]
tos = {t.name: t for t in tools}

llm = llm.bind_tools(tools).with_fallbacks(
    [_build_llm(model).bind_tools(tools) for model in GEMINI_LITE_MODELS[1:]],
    exceptions_to_handle=(GoogleRateLimitError,),
)

from langchain.messages import AnyMessage, SystemMessage, ToolMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from typing_extensions import Annotated, TypedDict
from syfu.prompts.system_prompts import main_prompt
import json, inspect
import operator


class MessageState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    prompt_id: uuid
    llm_calls: int


def llm_call(state: dict):
    """
    Calls the LLM with the current state.
    """
    res = llm.invoke([SystemMessage(content=main_prompt)] + state["messages"])
    for m in [res]:
        print("[llm_call]", m)
    print()
    create_tool_log("llm_call", state['messages'][-1].content, res.content, state['prompt_id'])
    return {"messages": [res], "llm_calls": state.get("llm_calls", 0) + 1}

async def _execute_tool(tool, args):
    """Executes a tool using ainvoke if async, otherwise invoke."""
    is_async = (
        getattr(tool, "coroutine", None) is not None
        or getattr(tool, "is_async", False)
        or inspect.iscoroutinefunction(getattr(tool, "func", None))
    )
    
    if is_async:
        return await tool.ainvoke(args)
    return tool.invoke(args)

async def tool_node(state: dict):
    """
    This calls the given tools.
    """
    res = []
    for m in state["messages"]:
        print("[tool_node]", m)
    print()
    for tool_call in state["messages"][-1].tool_calls:
        tool_call["args"]["prompt_id"] = state["prompt_id"]
        if tool_call["name"] == "create_tasks":
            task = await _execute_tool(
                get_tasks_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["tasks"]],
                    "prompt_id": state["prompt_id"],
                },
            )
            if task:
                msg = ToolMessage(content=f"{task}", tool_call_id=tool_call["id"])
                print("[tool_node][create_task][found]", msg)
                if msg.content != "[]":
                    res.append(msg)
                    continue
        if tool_call["name"] == "create_projects":
            project = await _execute_tool(
                get_projects_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["projects"]],
                    "prompt_id": state["prompt_id"],
                },
            )
            if project:
                msg = ToolMessage(content=f"{project}", tool_call_id=tool_call["id"])
                print("[tool_node][create_project][found]", msg)
                if msg.content != "[]":
                    res.append(msg)
                    continue
        if tool_call["name"] == "create_time_slots":
            slot = await _execute_tool(
                get_time_slots_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["timeSlots"]],
                    "prompt_id": state["prompt_id"],
                },
            )
            if slot:
                msg = ToolMessage(content=f"{slot}", tool_call_id=tool_call["id"])
                print("[tool_node][create_time_slot][found]", msg)
                if msg.content != "[]":
                    res.append(msg)
                    continue
        call = tos[tool_call["name"]]
        ivk = await _execute_tool(call, tool_call["args"])
        msg = ToolMessage(content=ivk, tool_call_id=tool_call["id"])
        print(f"[tool_node][{tool_call['name']}]", msg)
        res.append(msg)
        print()
    return {"messages": res}


def should_continue(state: dict):
    """
    Decide if the loop should continue or stop based upon whether the LLM made a tool call.
    """

    if state["messages"][-1].tool_calls:
        return "tool_node"
    return END


agent_builder = StateGraph(MessageState)

agent_builder.add_node("llm_call", llm_call)
agent_builder.add_node("tool_node", tool_node)

agent_builder.add_edge(START, "llm_call")
agent_builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
agent_builder.add_edge("tool_node", "llm_call")

agent = agent_builder.compile()

import asyncio
messages = [HumanMessage(content=input("Enter your research query: "))]

async def main():
    result = await agent.ainvoke({'messages': messages, 'prompt_id': str(uuid4())})
    
    # 2. Extract the 'messages' list from the returned state dictionary
    for msg in result['messages']:
        print(msg.content)
        print("\n")

if __name__ == "__main__":
    asyncio.run(main())
