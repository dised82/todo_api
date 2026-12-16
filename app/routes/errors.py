from http import HTTPStatus

from flask import jsonify
from psycopg import Error as dberr

from ..tools.errors import AppError


def register_errors(app):

    @app.errorhandler(AppError)
    def handle_app_error(e):
        return jsonify({"error": str(e)}), e.status

    @app.errorhandler(dberr)
    def handle_db_error(e):
        app.logger.exception("database error")
        return jsonify(
            {"error": "internal server error, please try again later"}
        ), HTTPStatus(500)
