from http import HTTPStatus

from flask import Blueprint, g, jsonify, request

from ..tools.auth import login_required
from ..tools.funcs import (
    delete_element,
    delete_list,
    get_element,
    get_list,
    get_lists,
    patch_element,
    patch_list,
    post_element,
    post_list,
)

bp = Blueprint("lists", __name__)


@bp.route("", methods=["GET"])
@login_required
def get_all_lists():
    resp = get_lists(g.user.id)

    return jsonify(resp), HTTPStatus.OK


@bp.route("", methods=["POST"])
@login_required
def create_lists():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    resp = post_list(g.user.id, name)

    return jsonify(resp), HTTPStatus.CREATED


@bp.get("/<int:list_id>")
@login_required
def get_one_list(list_id):
    resp = get_list(g.user.id, list_id)

    return jsonify(resp), HTTPStatus.OK


@bp.patch("/<int:list_id>")
@login_required
def modify_list(list_id):
    data = request.get_json(silent=True) or {}
    resp = patch_list(g.user.id, list_id, data.get("name", ""))

    return jsonify(resp), HTTPStatus.OK


@bp.delete("/<int:list_id>")
@login_required
def pop_list(list_id):
    data = delete_list(g.user.id, list_id)

    return jsonify(data), HTTPStatus.OK


# elements routes


@bp.get("/<int:list_id>/elements/<int:element_id>")
@login_required
def get_one_element(list_id, element_id):
    resp = get_element(g.user.id, list_id, element_id)

    return jsonify(resp), HTTPStatus.OK


@bp.post("/<int:list_id>/elements")
@login_required
def create_element(list_id):
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    content = data.get("content", "")
    resp = post_element(g.user.id, list_id, name, content)

    return jsonify(resp), HTTPStatus.CREATED


@bp.patch("/<int:list_id>/elements/<int:element_id>")
@login_required
def modify_element(list_id, element_id):
    data = request.get_json(silent=True) or {}
    resp = patch_element(g.user.id, list_id, element_id, data)

    return jsonify(resp), HTTPStatus.OK


@bp.delete("/<int:list_id>/elements/<int:element_id>")
@login_required
def pop_element(list_id, element_id):
    resp = delete_element(g.user.id, list_id, element_id)

    return jsonify(resp), HTTPStatus.OK
