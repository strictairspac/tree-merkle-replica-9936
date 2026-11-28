from pydantic import BaseModel, Field, model_validator


class PolicyInput(BaseModel):
    daily_allowance: int = Field(strict=True, ge=0, le=100_000)
    urgent_reserve: int = Field(strict=True, ge=0, le=100_000)

    @model_validator(mode="after")
    def check_reserve(self):
        if self.urgent_reserve > self.daily_allowance:
            raise ValueError("急查预留不能超过每日总额度")
        return self


class PolicyEntry(PolicyInput):
    district: str
    updated_by: str
    updated_at: int


class UsageEntry(BaseModel):
    district: str
    day: str
    allowance: int
    reserve: int
    used: int
    normal_available: int
    urgent_available: int
