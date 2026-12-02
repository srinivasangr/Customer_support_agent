from fastapi import HTTPException, Request, Response

from app import auth
from app.settings import settings

COOKIES = {"customer": "shopnest_session", "staff": "shopnest_desk"}


def _signed_in(user_type: str, request: Request) -> dict:
    user = auth.user_for_token(user_type, request.cookies.get(COOKIES[user_type]))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


def current_customer(request: Request) -> dict:
    return _signed_in("customer", request)


def current_staff(request: Request) -> dict:
    return _signed_in("staff", request)


def desk_admin(request: Request) -> dict:
    staff = _signed_in("staff", request)
    if staff["role"] != "admin":
        raise HTTPException(403, "Only Desk admins can do this.")
    return staff


def demo_operator(request: Request) -> dict:
    customer = _signed_in("customer", request)
    if "demo_operator" not in customer["permissions"]:
        raise HTTPException(403, "Only demo operators can do this.")
    return customer


def sign_in(user_type: str, email: str, password: str, response: Response) -> dict:
    try:
        token, user = auth.login(user_type, email, password)
    except auth.LoginError as error:
        raise HTTPException(401, str(error))
    response.set_cookie(COOKIES[user_type], token, httponly=True, samesite="lax",
                        secure=settings.cookie_secure, max_age=settings.session_hours * 3600)
    return user


def sign_out(user_type: str, request: Request, response: Response) -> None:
    auth.logout(request.cookies.get(COOKIES[user_type]))
    response.delete_cookie(COOKIES[user_type])
