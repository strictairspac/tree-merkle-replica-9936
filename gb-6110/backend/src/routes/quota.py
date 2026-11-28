from fastapi import APIRouter, Depends, HTTPException

from src.config.resources import engine
from src.controllers.access import identity, operator
from src.schemas.quota import PolicyEntry, PolicyInput, UsageEntry
from src.services import quota

router = APIRouter(prefix="/quota", tags=["Quota"])


@router.get("/usage", response_model=list[UsageEntry], dependencies=[Depends(identity)])
def usage(day: str | None = None):
    with engine.connect() as db:
        return quota.usage_view(db, day or quota.today())


@router.get("/policies", response_model=list[PolicyEntry], dependencies=[Depends(identity)])
def policies():
    with engine.connect() as db:
        return quota.list_policies(db)


@router.put("/policies/{district}", response_model=PolicyEntry)
def configure(district: str, form: PolicyInput, user=Depends(operator)):
    district = district.strip()
    if not 2 <= len(district) <= 64:
        raise HTTPException(422, "片区名称需为 2–64 个字符")
    with engine.begin() as db:
        return quota.set_policy(db, district, form, user["username"])
