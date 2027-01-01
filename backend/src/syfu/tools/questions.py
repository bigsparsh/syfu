"""Turn a clarification request into a bounded, interactive chat turn."""
import json
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel


class Question(BaseModel):
    question: str
    kind: Literal["single", "multiple", "text"]
    options: list[str]


@tool
def ask_user(questions: list[Question], prompt_id: str) -> str:
    """Pause for 1-5 clarifications or quiz questions. Call alone. Supply 2-6 short distinct
    options for single or multiple, [] for text. Never request passwords or secrets."""
    if not 1 <= len(questions) <= 5:
        return "Error: Provide one to five questions."
    for item in questions:
        item.question = item.question.strip()
        item.options = [x.strip() for x in item.options]
        if not 1 <= len(item.question) <= 350:
            return "Error: Each question must contain 1-350 characters."
        if item.kind == "text":
            if item.options:
                return "Error: Text questions require an empty options list."
        elif not 2 <= len(item.options) <= 6 or any(not x or len(x) > 140 for x in item.options):
            return "Error: Provide 2-6 short options."
        if len({x.casefold() for x in item.options}) != len(item.options):
            return "Error: Options must be distinct."
    return json.dumps(dict(questions=[q.model_dump() for q in questions]), ensure_ascii=False)
