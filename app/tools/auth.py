from functools import wraps

from flask import Response, current_app, g, request

from .errors import Unauthorized
from .funcs import get_user
from .session import get_session_user_id


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        current_app.config["AUTH_COOKIE_NAME"],
        token,
        max_age=current_app.config["SESSION_LIFETIME"],
        httponly=current_app.config["SESSION_COOKIE_HTTPONLY"],
        samesite=current_app.config["SESSION_COOKIE_SAMESITE"],
        secure=current_app.config["SESSION_COOKIE_SECURE"],
    )


def delete_session_cookie(response: Response) -> None:
    response.delete_cookie(
        current_app.config["AUTH_COOKIE_NAME"],
        httponly=current_app.config["SESSION_COOKIE_HTTPONLY"],
        samesite=current_app.config["SESSION_COOKIE_SAMESITE"],
        secure=current_app.config["SESSION_COOKIE_SECURE"],
    )


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        token = request.cookies.get(current_app.config["AUTH_COOKIE_NAME"])
        user_id = get_session_user_id(token)
        if user_id is None:
            raise Unauthorized("not logged in")
        user = get_user(user_id)
        if user is None:
            raise Unauthorized("not logged in")
        g.user = user
        return f(*args, **kwargs)

    return wrapper
