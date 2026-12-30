from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AssistantInput(Strict):
    message: str = Field(min_length=1, max_length=4000)


class ResearchInput(Strict):
    industry: str = Field(min_length=2, max_length=100)
    city: str = Field(min_length=2, max_length=100)
    country: str = Field(default="Zimbabwe", min_length=2, max_length=100)
    max_results: int = Field(default=5, ge=1, le=10)


class AssistantRun(Strict):
    task_type: Literal["assistant_chat"]
    input: AssistantInput


class ResearchRun(Strict):
    task_type: Literal["research_prospects"]
    input: ResearchInput
    execution_mode: Literal["prepare_only"] = "prepare_only"


# task_type is an allow-list (API Specification section 6).
AiRunRequest = Annotated[AssistantRun | ResearchRun, Field(discriminator="task_type")]
