from http import HTTPStatus

from flask import Blueprint, jsonify

bp = Blueprint("routes", __name__)

# the routes of the API (keep it in sync when a route is added)
commands = {
    "auth": [
        "POST /auth/signup",
        "POST /auth/login",
        "GET /auth/me",
        "POST /auth/logout",
    ],
    "lists": [
        "GET /lists",
        "POST /lists",
        "GET|PATCH|DELETE /lists/<id>",
    ],
    "elements": [
        "POST /lists/<id>/elements",
        "GET|PATCH|DELETE /lists/<id>/elements/<element_id>",
    ],
}


# here lies all the main routes
@bp.route("/")
@bp.route("/index")
def index():
    return jsonify(commands), HTTPStatus.OK
