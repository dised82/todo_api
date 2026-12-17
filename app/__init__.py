from flask import Flask

from .config import config
from .routes.errors import register_errors


def create_app(config_class=config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    register_errors(app)

    from app.routes.auth import bp as bp_auth
    from app.routes.routes import bp as bp_routes

    app.register_blueprint(bp_routes)
    app.register_blueprint(bp_auth, url_prefix="/auth")

    return app
