from http import HTTPStatus

from flask import Blueprint, current_app, g, jsonify, request

from ..tools.auth import delete_session_cookie, login_required, set_session_cookie

# from ..data.models import user
from ..tools.funcs import authenticate, post_user, validate_credentials
from ..tools.session import create_session, delete_session

bp = Blueprint("auth", __name__)


@bp.route("/me")
@login_required
def me():
    return jsonify(g.user), HTTPStatus.OK


@bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    user = authenticate(data.get("username", ""), data.get("password", ""))
    token = create_session(user.id)
    resp = jsonify(user)
    set_session_cookie(resp, token)
    return resp, HTTPStatus.OK


@bp.route("/logout", methods=["POST"])
def logout():
    token = request.cookies.get(current_app.config["AUTH_COOKIE_NAME"])
    delete_session(token)
    resp = jsonify({"message": "logged out"})
    delete_session_cookie(resp)

    return resp, HTTPStatus.OK


@bp.route("/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}
    validate_credentials(data.get("username", ""), data.get("password", ""))
    new_user = post_user(data.get("username", ""), data.get("password", ""))
    return jsonify(new_user), HTTPStatus.CREATED
