"""HTML page routes (data is loaded client-side from the REST API)."""
import json
from pathlib import Path

from flask import Blueprint, current_app, render_template

pages_bp = Blueprint("pages", __name__)


def _json_file(name):
    p = Path(current_app.config["MODELS_DIR"]) / name
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        return None


@pages_bp.get("/")
def index():
    return render_template("index.html")


@pages_bp.get("/patients")
def patients():
    return render_template("patients.html")


@pages_bp.get("/patients/<patient_id>")
def patient_detail(patient_id):
    return render_template("patient_detail.html", patient_id=patient_id)


@pages_bp.get("/analysis")
def analysis():
    return render_template("analysis.html", default_threshold=current_app.config["DEFAULT_THRESHOLD"],
                           max_mb=current_app.config["MAX_UPLOAD_MB"])


@pages_bp.get("/reports")
def reports():
    return render_template("reports.html", analysis_id=None)


@pages_bp.get("/reports/<int:analysis_id>")
def report_view(analysis_id):
    return render_template("reports.html", analysis_id=analysis_id)


@pages_bp.get("/history")
def history():
    return render_template("history.html")


@pages_bp.get("/about")
def about():
    return render_template("about.html")


@pages_bp.get("/about-model")
def about_model():
    return render_template("about_model.html", model_cfg=_json_file("model_config.json"),
                           pre_cfg=_json_file("preprocessing_config.json"),
                           metrics=_json_file("evaluation_metrics.json"))
