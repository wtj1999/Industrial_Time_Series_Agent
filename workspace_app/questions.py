"""Structured questions and responses for an interrupted workspace run."""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Annotated
from uuid import uuid4

from langchain_core.tools import tool
from pydantic import BaseModel, Field, StringConstraints, field_validator

from .tool_settings import ASK_USER_TOOL

AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
SelectedAnswers = Annotated[list[AnswerText], Field(min_length=1, max_length=4)]


class QuestionOption(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] = ''


class UserQuestion(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    header: Annotated[str, StringConstraints(strip_whitespace=True, max_length=48)] | None = None
    options: list[QuestionOption] = Field(default_factory=list, max_length=4)
    multi_select: bool = False

    @field_validator('options')
    @classmethod
    def unique_options(cls, options: list[QuestionOption]) -> list[QuestionOption]:
        if len({option.label for option in options}) != len(options):
            raise ValueError('选项名称不能重复')
        return options


class AskQuestions(BaseModel):
    questions: list[UserQuestion] = Field(min_length=1, max_length=4)


class QuestionReply(BaseModel):
    request_id: Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{32}$')]
    answers: list[SelectedAnswers] = Field(min_length=1)


class InvalidQuestion(ValueError):
    pass


@tool(ASK_USER_TOOL, args_schema=AskQuestions)
def ask_user_question(questions: list[UserQuestion]) -> str:
    """Ask for missing information or a user choice needed to continue the task.

    Ask related questions in one call. Use options for clear choices or omit them for free text.
    Use multi_select only when several options may apply. Check available workspace evidence first.
    The user's response arrives as the result of this call, then continue the same task.
    """
    return '当前任务无法等待用户回答。请说明缺少的信息。'


@dataclass
class PendingQuestion:
    batches: list[list[UserQuestion]]
    id: str = field(default_factory=lambda: uuid4().hex)
    future: asyncio.Future = field(default_factory=lambda: asyncio.get_running_loop().create_future())

    @classmethod
    def from_interrupt(cls, value: dict) -> 'PendingQuestion':
        try:
            actions = value['action_requests']
            if not actions or any(action['name'] != ASK_USER_TOOL for action in actions):
                raise ValueError
            return cls([AskQuestions.model_validate(action['args']).questions for action in actions])
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidQuestion('模型生成的提问格式不正确，请重试任务。') from exc

    def public(self) -> dict:
        return {'id': self.id, 'questions': [
            question.model_dump() for batch in self.batches for question in batch
        ]}

    def response(self, answers: list[list[str]]) -> dict:
        if len(answers) != sum(len(batch) for batch in self.batches):
            raise InvalidQuestion('请为每个问题填写答案。')
        decisions = []
        remaining = iter(answers)
        for batch in self.batches:
            results = []
            for question in batch:
                choices = next(remaining)
                options = {option.label for option in question.options}
                if len(choices) > 1 and (
                    not question.multi_select or len(choices) != len(set(choices)) or not set(choices) <= options
                ):
                    raise InvalidQuestion('请按提问允许的方式选择答案。')
                results.append({'question': question.question, 'answer': choices[0] if len(choices) == 1 else choices})
            decisions.append({'type': 'respond', 'message': json.dumps(results, ensure_ascii=False)})
        return {'decisions': decisions}
