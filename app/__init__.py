"""Builds the application and connects all the parts together."""
from pathlib import Path
from flask import Flask
from . import auth, auditlog, documents, model, search, security
from .config import Config


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)           # tests can use temporary folders and settings

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)

    security.init_app(app)
    app.teardown_appcontext(model.close_db)
    app.register_blueprint(auth.bp)
    app.register_blueprint(documents.bp)
    app.register_blueprint(auditlog.bp)
    app.register_blueprint(search.bp)

    with app.app_context():
        model.init_db()
    return app