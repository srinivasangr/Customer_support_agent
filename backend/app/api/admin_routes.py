from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.agent import chaos
from app.api.deps import demo_operator
from app.store import usage

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(demo_operator)])


class FailureIn(BaseModel):
    name: str
    on: bool


@router.get("/chaos")
def get_chaos():
    return {"failures": chaos.current()}


@router.put("/chaos")
def set_chaos(body: FailureIn):
    try:
        chaos.switch(body.name, body.on)
    except KeyError:
        raise HTTPException(404, f"Unknown failure: {body.name}")
    return {"failures": chaos.current()}


@router.post("/chaos/reset")
def reset_chaos():
    chaos.reset()
    return {"failures": chaos.current()}


@router.get("/metrics")
def get_metrics(hours: int = 24):
    return {"metrics": usage.metrics(hours)}
