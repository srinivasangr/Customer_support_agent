import json
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from app.api.deps import current_customer, sign_in, sign_out
from app.settings import DATA_DIR, settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, response: Response):
    return {"customer": sign_in("customer", body.email, body.password, response)}


@router.post("/logout")
def logout(request: Request, response: Response):
    sign_out("customer", request, response)
    return {"ok": True}


@router.get("/me")
def me(customer: dict = Depends(current_customer)):
    return {"customer": customer}


@lru_cache(maxsize=1)
def _demo_accounts() -> dict[str, list[dict]]:
    """The seeded demo logins. The database keeps only password hashes; the plain demo passwords live in the
    seed file, so they are read from there."""
    dataset = json.loads((DATA_DIR / "seed" / "dataset.json").read_text(encoding="utf-8"))

    def logins(rows: list[dict]) -> list[dict]:
        return [{"name": r["name"], "email": r["email"], "password": r["demo_password"]} for r in rows]

    return {"customer": logins(dataset["customers"]), "staff": logins(dataset["staff_users"])}


@router.get("/demo-accounts")
def demo_accounts(kind: Literal["customer", "staff"] = "customer"):
    return {"accounts": _demo_accounts()[kind] if settings.show_demo_accounts else []}

