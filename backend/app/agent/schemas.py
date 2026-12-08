from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Short = Annotated[str, Field(max_length=240)]
ChartType = Literal["bar", "line", "pie", "radar", "table", "none"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Turn(Strict):
    dataset_id: str = Field(max_length=40)
    question: str = Field(min_length=1, max_length=1400)
    answer: str = Field(max_length=1500)
    clarification: Short = ""

class ToolContext(Strict):
    name: Short
    arguments: dict = Field(default_factory=dict, max_length=24)

class AskRequest(Strict):
    dataset_id: str = Field(min_length=1, max_length=40)
    question: str = Field(min_length=1, max_length=1400)
    clarification: Short = ""
    history: list[Turn] = Field(default_factory=list, max_length=6)
    analysis_context: ToolContext | None = None

class PlanStep(Strict):
    objective: Short
    tool_name: Short
    arguments: str = Field(default="{}", max_length=4000)

class Activity(Strict):
    number: int
    objective: str
    tool: str
    status: Literal["planned", "running", "completed", "failed", "skipped", "awaiting approval", "rejected"]
    arguments: dict = Field(default_factory=dict)
    observation: dict = Field(default_factory=dict)
    duration_ms: int | None = None
    error: str | None = None
    fallback: str | None = None

class Plan(Strict):
    status: Literal["query", "clarification", "unsupported", "tool", "multi_tool"]
    intent: Short
    steps: list[PlanStep] = Field(default_factory=list, max_length=4)
    recommended_dataset_id: str | None = Field(default=None, max_length=40)
    tool_name: Short = ""
    tool_arguments: str = Field(default="", max_length=4000)
    clarification_question: Short = ""
    clarification_options: list[Short] = Field(default_factory=list, max_length=5)
    required_metrics: list[Short] = Field(default_factory=list, max_length=12)
    relevant_tables: list[Short] = Field(default_factory=list, max_length=6)
    sql: str = Field(default="", max_length=6000)
    chart_type: ChartType = "table"
    chart_title: Short = ""
    x_key: Short = ""
    y_keys: list[Short] = Field(default_factory=list, max_length=8)
    assumptions: list[Short] = Field(default_factory=list, max_length=6)
    limitations: list[Short] = Field(default_factory=list, max_length=6)

class Interpretation(Strict):
    answer: str = Field(min_length=1, max_length=1000)
    insights: list[Short] = Field(default_factory=list, max_length=3)
    interpretation: Short = ""
    limitations: list[Short] = Field(default_factory=list, max_length=4)

class Chart(Strict):
    type: ChartType
    title: str
    x_key: str = ""
    y_keys: list[str] = Field(default_factory=list)

class Response(Strict):
    status: Literal["query", "clarification", "unsupported", "error"]
    answer: str = ""
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    sql: str | None = None
    query_purpose: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[dict] = Field(default_factory=list)
    chart: Chart | None = None
    insights: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    data_source: dict
    row_count: int = 0
    execution_time_ms: int | None = None
    workflow_steps: list[str] = Field(default_factory=list)
    coverage: dict = Field(default_factory=dict)
    selected_metrics: list[str] = Field(default_factory=list)
    analysis: dict | None = None
    visualizations: list[dict] = Field(default_factory=list)
    recommended_dataset: dict | None = None
    goal: str = ""
    activity: list[Activity] = Field(default_factory=list)

