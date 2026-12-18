"""CardioVision AI backend package."""
import logging
from logging.handlers import RotatingFileHandler

from flask import Flask, jsonify, render_template, request

from config import Config
from database import db


def configure_logging(app):
    Config.LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    fh = RotatingFileHandler(Config.LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3)
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        root.addHandler(fh)
        root.addHandler(sh)


def create_app(config_overrides=None):
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)
    configure_logging(app)
    log = logging.getLogger("cardiovision")

    for d in ("UPLOAD_DIR", "RESULTS_DIR", "LOG_DIR"):
        app.config[d].mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    app.config["DB_READY"] = False
    with app.app_context():
        try:
            db.create_all()
            app.config["DB_READY"] = True
            log.info("Database connected and tables ensured.")
        except Exception as exc:  # keep app alive so /api/health can report the problem
            log.error("Database connection failed: %s", exc)

    from backend.routes.api import api_bp
    from backend.routes.pages import pages_bp
    app.register_blueprint(api_bp, url_prefix="/api")
    app.register_blueprint(pages_bp)

    @app.errorhandler(413)
    def too_large(_e):
        return _err(f"File too large. Maximum upload size is {app.config['MAX_UPLOAD_MB']} MB.", 413)

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return _err("Resource not found.", 404)
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(500)
    def server_error(_e):
        log.exception("Unhandled server error")
        if request.path.startswith("/api/"):
            return _err("Internal server error.", 500)
        return render_template("error.html", code=500, message="Something went wrong on the server."), 500

    return app


def _err(message, code):
    return jsonify({"success": False, "error": message}), code
