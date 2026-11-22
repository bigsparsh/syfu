"""The SYFU LangGraph agent.

The graph keeps a separate conversation per ``prompt_id`` (used as the
LangGraph ``thread_id``). A fresh ``prompt_id`` is created by the API layer for
every new chat thread and the same id is echoed back to the client so it can
continue that thread on the next message.
"""

import inspect
import operator
import os
from pathlib import Path
from typing import Annotated, AsyncIterator
from uuid import uuid4

from dotenv import load_dotenv
from langchain.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleRateLimitError
from langchain_core.messages import AIMessageChunk
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from syfu.prompts.system_prompts import main_prompt
from syfu.tools.agenda import (
    create_agendas,
    delete_agendas,
    get_agenda_by_id,
    get_agendas,
    get_agendas_by_title,
    update_agendas,
)
from syfu.tools.points import POINT_TOOLS
from syfu.tools.projects import (
    create_projects,
    delete_projects,
    get_project_by_id,
    get_projects,
    get_projects_by_title,
    update_projects,
)
from syfu.tools.tasks import (
    complete_task,
    create_tasks,
    delete_tasks,
    get_task_by_id,
    get_tasks,
    get_tasks_by_title,
    update_tasks,
)
from syfu.tools.timetable import (
    create_time_slots,
    create_timetables,
    delete_time_slots,
    delete_timetables,
    get_time_slot_by_id,
    get_time_slots,
    get_time_slots_by_timetable,
    get_time_slots_by_title,
    get_timetable_by_id,
    get_timetables,
    update_time_slots,
    update_timetables,
)
from syfu.tools.web_research import deep_search, web_search
from syfu.utils.file_handling import create_tool_log

BACKEND_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(BACKEND_ROOT / ".env")

GEMINI_LITE_MODELS = [
    m.strip()
    for m in os.getenv(
        "SYFU_GEMINI_MODELS",
        "gemini-3.1-flash-lite,gemini-3.5-flash-lite,gemini-2.5-flash-lite",
    ).split(",")
    if m.strip()
]

TOOLS = [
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
    # Time slots
    create_time_slots,
    get_time_slots,
    get_time_slot_by_id,
    get_time_slots_by_title,
    delete_time_slots,
    update_time_slots,
    get_time_slots_by_timetable,
    # Agendas
    create_agendas,
    get_agendas,
    get_agenda_by_id,
    get_agendas_by_title,
    delete_agendas,
    update_agendas,
    # Points (sub-items of tasks / projects / agendas)
    *POINT_TOOLS,
    # Research
    web_search,
    deep_search,
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def _build_llm(model: str):
    return ChatGoogleGenerativeAI(model=model)


def _build_tool_llm():
    llm = _build_llm(GEMINI_LITE_MODELS[0]).bind_tools(TOOLS)
    return llm.with_fallbacks(
        [_build_llm(model).bind_tools(TOOLS) for model in GEMINI_LITE_MODELS[1:]],
        exceptions_to_handle=(GoogleRateLimitError,),
    )


llm = _build_tool_llm()


class MessageState(TypedDict):
    messages: Annotated[list[AnyMessage], operator.add]
    prompt_id: str
    llm_calls: int


def llm_call(state: dict):
    """Call the LLM with the current state."""
    res = llm.invoke([SystemMessage(content=main_prompt)] + state["messages"])
    print("[llm_call]", res)
    print()
    create_tool_log(
        "llm_call",
        state["messages"][-1].content,
        res.content,
        state["prompt_id"],
    )
    return {"messages": [res], "llm_calls": state.get("llm_calls", 0) + 1}


async def _execute_tool(tool, args):
    """Execute a tool using ainvoke if async, otherwise invoke."""
    is_async = (
        getattr(tool, "coroutine", None) is not None
        or getattr(tool, "is_async", False)
        or inspect.iscoroutinefunction(getattr(tool, "func", None))
    )

    if is_async:
        return await tool.ainvoke(args)
    return tool.invoke(args)


async def tool_node(state: dict):
    """Execute every tool call attached to the last AI message."""
    res = []
    for m in state["messages"]:
        print("[tool_node]", m)
    print()

    prompt_id = state["prompt_id"]

    for tool_call in state["messages"][-1].tool_calls:
        tool_call["args"]["prompt_id"] = prompt_id

        # Avoid creating duplicate entities: look for same-title entries first.
        if tool_call["name"] == "create_tasks":
            task = await _execute_tool(
                get_tasks_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["tasks"]],
                    "prompt_id": prompt_id,
                },
            )
            if task and task != "[]":
                msg = ToolMessage(
                    content=f"{task}",
                    tool_call_id=tool_call["id"],
                    name=tool_call["name"],
                )
                print("[tool_node][create_task][found]", msg)
                res.append(msg)
                continue

        if tool_call["name"] == "create_projects":
            project = await _execute_tool(
                get_projects_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["projects"]],
                    "prompt_id": prompt_id,
                },
            )
            if project and project != "[]":
                msg = ToolMessage(
                    content=f"{project}",
                    tool_call_id=tool_call["id"],
                    name=tool_call["name"],
                )
                print("[tool_node][create_project][found]", msg)
                res.append(msg)
                continue

        if tool_call["name"] == "create_time_slots":
            slot = await _execute_tool(
                get_time_slots_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["timeSlots"]],
                    "prompt_id": prompt_id,
                },
            )
            if slot and slot != "[]":
                msg = ToolMessage(
                    content=f"{slot}",
                    tool_call_id=tool_call["id"],
                    name=tool_call["name"],
                )
                print("[tool_node][create_time_slot][found]", msg)
                res.append(msg)
                continue

        if tool_call["name"] == "create_agendas":
            agenda = await _execute_tool(
                get_agendas_by_title,
                {
                    "title": [x["title"] for x in tool_call["args"]["agendas"]],
                    "prompt_id": prompt_id,
                },
            )
            if agenda and agenda != "[]":
                msg = ToolMessage(
                    content=f"{agenda}",
                    tool_call_id=tool_call["id"],
                    name=tool_call["name"],
                )
                print("[tool_node][create_agenda][found]", msg)
                res.append(msg)
                continue

        call = TOOLS_BY_NAME[tool_call["name"]]
        ivk = await _execute_tool(call, tool_call["args"])
        msg = ToolMessage(
            content=ivk,
            tool_call_id=tool_call["id"],
            name=tool_call["name"],
        )
        print(f"[tool_node][{tool_call['name']}]", msg)
        res.append(msg)
        print()

    return {"messages": res}


def should_continue(state: dict):
    """Continue if the LLM made a tool call, otherwise stop."""
    if state["messages"][-1].tool_calls:
        return "tool_node"
    return END


agent_builder = StateGraph(MessageState)
agent_builder.add_node("llm_call", llm_call)
agent_builder.add_node("tool_node", tool_node)
agent_builder.add_edge(START, "llm_call")
agent_builder.add_conditional_edges("llm_call", should_continue, ["tool_node", END])
agent_builder.add_edge("tool_node", "llm_call")

# The checkpointer keeps one message history per ``thread_id`` (= prompt_id).
agent = agent_builder.compile(checkpointer=InMemorySaver())


def new_prompt_id() -> str:
    """Generate the UUID that identifies a chat thread."""
    return str(uuid4())


def _config(prompt_id: str) -> dict:
    return {"configurable": {"thread_id": prompt_id}}


def _text(content) -> str:
    """Normalise a LangChain message's content into plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(content or "")


def _input(message: str, prompt_id: str) -> dict:
    return {
        "messages": [HumanMessage(content=message)],
        "prompt_id": prompt_id,
    }


async def run_agent(message: str, prompt_id: str) -> str:
    """Run the agent to completion and return the final assistant reply."""
    result = await agent.ainvoke(_input(message, prompt_id), config=_config(prompt_id))
    return _text(result["messages"][-1].content)


async def stream_agent(message: str, prompt_id: str) -> AsyncIterator[dict]:
    """Yield NDJSON-friendly events while the agent runs.

    Events:
        ``{"type": "meta", "prompt_id": ...}``
        ``{"type": "token", "text": ...}``
        ``{"type": "status", "message": ...}``
        ``{"type": "done", "prompt_id": ...}``
    """
    yield {"type": "meta", "prompt_id": prompt_id}

    async for mode, chunk in agent.astream(
        _input(message, prompt_id),
        config=_config(prompt_id),
        stream_mode=["messages", "updates"],
    ):
        if mode == "messages":
            msg, _metadata = chunk
            if isinstance(msg, AIMessageChunk):
                text = _text(msg.content)
                if text:
                    yield {"type": "token", "text": text}
        elif mode == "updates":
            for node, update in (chunk or {}).items():
                if node != "tool_node":
                    continue
                for tool_message in (update or {}).get("messages", []):
                    name = getattr(tool_message, "name", None)
                    if name:
                        yield {"type": "status", "message": name}

    yield {"type": "done", "prompt_id": prompt_id}
