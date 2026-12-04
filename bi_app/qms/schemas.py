"""Request and response models for the QMS query service."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, TypeAdapter, model_validator

OptionId = Annotated[str, StringConstraints(min_length=1)]
TableValue = str | int | FiniteFloat | bool | None


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    option_ids: list[OptionId]


class QmsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=200)
    query: str | None = Field(default=None, max_length=10000)
    confirm: Selection | None = None

    @model_validator(mode="after")
    def require_question_or_confirmation(self):
        if (self.query is None) == (self.confirm is None):
            raise ValueError("请提供问题或确认选项其中一个")
        if self.query is not None:
            self.query = self.query.strip()
            if not self.query:
                raise ValueError("查询问题不能为空")
        return self


class Option(BaseModel):
    id: OptionId
    label: str
    detail: str | None = None


class ConfirmationReply(BaseModel):
    payload: Selection


class Confirmation(BaseModel):
    selection_mode: Literal["single", "multiple"]
    options: list[Option]
    preselect: list[OptionId] = Field(default_factory=list)
    reply_with: ConfirmationReply | None = Field(default=None, exclude=True)
    page_size: int = Field(default=10, ge=1, le=100)
    shown_count: int | None = Field(default=None, ge=0)
    total_count: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def normalize_options(self):
        shown = len(self.options)
        grouped: dict[str, list[Option]] = {}
        for option in self.options:
            grouped.setdefault(option.id, []).append(option)
        # Some versions list multiple document names for the same standard ID.
        # Expose a single selectable item while retaining the supplied names and sources.
        self.options = [
            Option(
                id=option_id,
                label=" / ".join(dict.fromkeys(option.label for option in group)),
                detail="；".join(dict.fromkeys(option.detail for option in group if option.detail)) or None,
            )
            for option_id, group in grouped.items()
        ]
        initial = self.preselect or (self.reply_with.payload.option_ids if self.reply_with else [])
        self.preselect = list(dict.fromkeys(option_id for option_id in initial if option_id in grouped))
        if self.selection_mode == "single":
            self.preselect = self.preselect[:1]
        if self.shown_count is None:
            self.shown_count = shown
        return self


class QmsOptions(BaseModel):
    status: Literal["need_confirm"]
    content_type: Literal["options"]
    message: str = ""
    confirm: Confirmation


class QmsTable(BaseModel):
    status: Literal["success"]
    content_type: Literal["table"]
    message: str = ""
    empty: bool = False
    row_count: int | None = Field(default=None, ge=0)
    total_count: int | None = Field(default=None, ge=0)
    page_size: int = Field(default=10, ge=1, le=100)
    query_scope: list[str] = Field(default_factory=list)
    inspect_type: int | None = None
    columns: dict[str, str]
    data: list[dict[str, TableValue]]

    @model_validator(mode="after")
    def normalize_table(self):
        if self.empty and self.data:
            raise ValueError("空结果不能包含数据行")
        self.empty = not self.data
        self.data = [{key: value for key, value in row.items() if key in self.columns} for row in self.data]
        return self


class QmsError(BaseModel):
    status: Literal["error"]
    content_type: Literal["text"]
    message: str


qms_response = TypeAdapter(Annotated[QmsOptions | QmsTable | QmsError, Field(discriminator="status")])
