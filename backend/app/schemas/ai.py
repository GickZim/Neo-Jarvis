from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssistantInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=4000)


class AiRunRequest(BaseModel):
    """task_type is an allow-list (API Specification section 6)."""

    model_config = ConfigDict(extra="forbid")

    task_type: Literal["assistant_chat"]
    input: AssistantInput
