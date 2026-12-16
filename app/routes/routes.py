from http import HTTPStatus

from flask import Blueprint, jsonify


bp = Blueprint("routes", __name__)

commands = {"signup": {"type": "GET", "verb": "link/signup/<type:data>"}}


# here lies all the main routes
@bp.route("/")
@bp.route("/index")
def index():
    return jsonify(commands), HTTPStatus.OK
