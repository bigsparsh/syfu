import os

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleRateLimitError

from src.background.prompts import system_prompt
from src.background.tools.brain import *
from src.background.tools.context import *

load_dotenv()

GEMINI_LITE_MODELS = [
    m.strip()
    for m in os.getenv(
        "SYFU_GEMINI_MODELS",
        "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-2.5-flash-lite",
    ).split(",")
    if m.strip()
]


def _build_llm(model: str):
    return ChatGoogleGenerativeAI(model=model)


llm = _build_llm(GEMINI_LITE_MODELS[0])

tools = [
    # Context
    update_long_term_context,
    update_short_term_context,
    get_short_term_context,
    get_long_term_context,
    # Brain Manipulation
    get_index,
    update_index,
    list_brain,
    update_brain_file,
    create_brain_folder,
    get_brain_file,
    get_uuid,
    create_brain_file,
    move_brain_file,
    delete_brain_file,
]

tos = {t.name: t for t in tools}

llm = llm.bind_tools(tools).with_fallbacks(
    [_build_llm(model).bind_tools(tools) for model in GEMINI_LITE_MODELS[1:]],
    exceptions_to_handle=(GoogleRateLimitError,),
)


def invoke_llm(query: str):
    return llm.invoke(f"{system_prompt} {query}")
