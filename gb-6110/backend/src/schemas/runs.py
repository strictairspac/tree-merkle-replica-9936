from pydantic import BaseModel, Field
from src.constants.job_state import JobState


class RunInput(BaseModel):
    parameter: int = Field(strict=True, ge=1)
    urgent: bool = False


class RunEntry(BaseModel):
    id: int
    case_id: int
    case_title: str
    status: JobState
    parameter: int
    urgent: bool
    actor: str
    created_at: int
    started_at: int | None
    finished_at: int | None
    wait_reason: str | None
    wait_until: int | None
    quota_day: str | None
    quota_cost: int | None
    result: dict | None
    failure: str | None
    digest: str | None
