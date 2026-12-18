"""REST API. All responses are JSON: {success: bool, ...}."""
import logging
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request, send_from_directory
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.ai.predict import ModelError, get_predictor
from backend.services.analysis_service import delete_analysis_files, run_analysis
from backend.utils.files import UploadError
from backend.utils.validators import validate_patient
from database import AnalysisHistory, Patient, db

api_bp = Blueprint("api", __name__)
log = logging.getLogger("cardiovision.api")


def ok(payload=None, code=200, **extra):
    body = {"success": True}
    if payload:
        body.update(payload)
    body.update(extra)
    return jsonify(body), code


def fail(message, code=400, **extra):
    return jsonify({"success": False, "error": message, **extra}), code


@api_bp.errorhandler(SQLAlchemyError)
def db_error(exc):
    db.session.rollback()
    log.error("Database error: %s", exc)
    return fail("Database error. Check the database connection and try again.", 503)


# ----------------------------------------------------------------- health
@api_bp.get("/health")
def health():
    cfg = current_app.config
    db_ok = True
    try:
        db.session.execute(db.text("SELECT 1"))
    except Exception as exc:
        db_ok = False
        log.error("Health check DB failure: %s", exc)
    models = Path(cfg["MODELS_DIR"])
    files = {n: (models / n).exists() for n in
             ("best_model.pth", "model_config.json", "preprocessing_config.json")}
    model_status = "files_missing"
    if all(files.values()):
        try:
            get_predictor(models)
            model_status = "loaded"
        except ModelError as exc:
            model_status = f"error: {exc}"[:300]
    healthy = db_ok and model_status == "loaded"
    return jsonify({"success": True, "status": "healthy" if healthy else "degraded",
                    "database": "connected" if db_ok else "unavailable",
                    "model": model_status, "model_files": files}), 200


# --------------------------------------------------------------- patients
def _new_patient_id():
    for _ in range(10):
        pid = f"CV-{datetime.now():%y%m%d}-{secrets.token_hex(2).upper()}"
        if not Patient.query.filter_by(patient_id=pid).first():
            return pid
    raise RuntimeError("Could not generate a unique patient ID.")


@api_bp.get("/patients")
def list_patients():
    q = (request.args.get("q") or "").strip()
    query = Patient.query
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Patient.patient_id.ilike(like), Patient.name.ilike(like)))
    patients = query.order_by(Patient.created_at.desc()).all()
    return ok({"patients": [p.to_dict(with_counts=True) for p in patients], "count": len(patients)})


@api_bp.post("/patients")
def create_patient():
    clean, errors = validate_patient(request.get_json(silent=True) or {})
    if errors:
        return fail("Validation failed.", 400, details=errors)
    pid = clean.pop("patient_id", None) or _new_patient_id()
    if Patient.query.filter_by(patient_id=pid).first():
        return fail(f"Patient ID '{pid}' already exists.", 409)
    patient = Patient(patient_id=pid, **clean)
    db.session.add(patient)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return fail(f"Patient ID '{pid}' already exists.", 409)
    return ok({"patient": patient.to_dict()}, 201)


def _get_patient_or_404(patient_id):
    return Patient.query.filter_by(patient_id=patient_id).first()


@api_bp.get("/patients/<patient_id>")
def get_patient(patient_id):
    p = _get_patient_or_404(patient_id)
    if not p:
        return fail("Patient not found.", 404)
    return ok({"patient": p.to_dict(with_counts=True), "analyses": [a.to_dict() for a in p.analyses]})


@api_bp.put("/patients/<patient_id>")
def update_patient(patient_id):
    p = _get_patient_or_404(patient_id)
    if not p:
        return fail("Patient not found.", 404)
    clean, errors = validate_patient(request.get_json(silent=True) or {}, partial=True)
    clean.pop("patient_id", None)  # public ID is immutable
    if errors:
        return fail("Validation failed.", 400, details=errors)
    for k, v in clean.items():
        setattr(p, k, v)
    db.session.commit()
    return ok({"patient": p.to_dict()})


@api_bp.delete("/patients/<patient_id>")
def delete_patient(patient_id):
    p = _get_patient_or_404(patient_id)
    if not p:
        return fail("Patient not found.", 404)
    for a in p.analyses:
        delete_analysis_files(a)
    db.session.delete(p)
    db.session.commit()
    return ok({"message": f"Patient {patient_id} and related analyses were deleted."})


# ---------------------------------------------------------------- predict
@api_bp.post("/predict")
def predict():
    patient_id = (request.form.get("patient_id") or "").strip()
    patient = _get_patient_or_404(patient_id) if patient_id else None
    if not patient:
        return fail("Select a registered patient before running an analysis.", 400)
    try:
        threshold = float(request.form.get("threshold") or current_app.config["DEFAULT_THRESHOLD"])
    except ValueError:
        return fail("Threshold must be a number between 0 and 1.", 400)
    files = request.files.getlist("files") or request.files.getlist("file")
    try:
        rec = run_analysis(patient, files, threshold)
    except UploadError as exc:
        return fail(str(exc), 400)
    code = getattr(rec, "http_status", 500)
    if rec.status == "completed":
        return ok({"analysis": rec.to_dict(), "message": "Segmentation completed."}, 201)
    return fail(rec.error_message or "Analysis failed.", code, analysis=rec.to_dict())


# ---------------------------------------------------------------- history
def _parse_date(s):
    try:
        return datetime.strptime(s, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


@api_bp.get("/analysis-history")
def analysis_history():
    q = AnalysisHistory.query
    pid = (request.args.get("patient_id") or "").strip()
    if pid:
        q = q.filter(AnalysisHistory.patient_id.ilike(f"%{pid}%"))
    status = (request.args.get("status") or "").strip()
    if status:
        q = q.filter(AnalysisHistory.status == status)
    d_from, d_to = _parse_date(request.args.get("date_from")), _parse_date(request.args.get("date_to"))
    if d_from:
        q = q.filter(AnalysisHistory.analysis_date >= d_from)
    if d_to:
        q = q.filter(AnalysisHistory.analysis_date < d_to + timedelta(days=1))
    rows = q.order_by(AnalysisHistory.analysis_date.desc()).limit(500).all()
    return ok({"analyses": [a.to_dict() for a in rows], "count": len(rows)})


@api_bp.get("/analysis-history/<int:analysis_id>")
def analysis_detail(analysis_id):
    a = db.session.get(AnalysisHistory, analysis_id)
    if not a:
        return fail("Analysis not found.", 404)
    return ok({"analysis": a.to_dict()})


@api_bp.delete("/analysis-history/<int:analysis_id>")
def delete_analysis(analysis_id):
    a = db.session.get(AnalysisHistory, analysis_id)
    if not a:
        return fail("Analysis not found.", 404)
    delete_analysis_files(a)
    db.session.delete(a)
    db.session.commit()
    return ok({"message": f"Analysis {analysis_id} deleted."})


def _send_result(filename, download_name=None, as_attachment=False):
    safe = Path(filename).name
    return send_from_directory(current_app.config["RESULTS_DIR"], safe, as_attachment=as_attachment,
                               download_name=download_name or safe)


@api_bp.get("/analysis-history/<int:analysis_id>/download")
def download_output(analysis_id):
    a = db.session.get(AnalysisHistory, analysis_id)
    if not a or a.status != "completed" or not a.output_file:
        return fail("No completed segmentation file is available for this analysis.", 404)
    if not (Path(current_app.config["RESULTS_DIR"]) / Path(a.output_file).name).exists():
        return fail("The result file is no longer on the server.", 410)
    return _send_result(a.output_file, as_attachment=True)


@api_bp.get("/analysis-history/<int:analysis_id>/preview")
def preview(analysis_id):
    a = db.session.get(AnalysisHistory, analysis_id)
    if not a or not a.preview_file:
        return fail("No preview available.", 404)
    if not (Path(current_app.config["RESULTS_DIR"]) / Path(a.preview_file).name).exists():
        return fail("Preview file missing.", 410)
    return _send_result(a.preview_file)


# ---------------------------------------------------------------- reports
def build_report(a: AnalysisHistory) -> dict:
    d = a.to_dict()
    p = a.patient
    stats = d.get("result_stats") or {}
    return {
        "report_title": "CardioVision AI - Experimental Segmentation Report",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "patient": p.to_dict() if p else {"patient_id": a.patient_id},
        "analysis": {"analysis_id": a.id, "analysis_date": d["analysis_date"], "status": a.status,
                     "error_message": a.error_message},
        "model_output": {   # actual output of the trained model
            "model_name": a.model_name, "threshold": a.threshold, "segmentation_file": a.output_file,
            "format": "NIfTI (.nii.gz) binary mask",
        },
        "calculated_from_mask": {   # arithmetic on the model mask + image spacing
            "segmented_voxels": stats.get("segmented_voxels"),
            "segmented_volume_mm3": stats.get("segmented_volume_mm3"),
            "slices_with_segmentation": stats.get("slices_with_segmentation"),
            "processing_seconds": stats.get("processing_seconds"),
        },
        "input_image_description": d.get("image_info"),
        "disclaimer": ("EXPERIMENTAL ACADEMIC PROTOTYPE. This model is not clinically validated and is not a "
                       "diagnostic medical device. Output must not be used for diagnosis or treatment decisions."),
    }


@api_bp.get("/reports/<int:analysis_id>")
def report(analysis_id):
    a = db.session.get(AnalysisHistory, analysis_id)
    if not a:
        return fail("Analysis not found.", 404)
    data = build_report(a)
    if request.args.get("download") == "1":
        html = render_template("report_document.html", r=data, analysis=a)
        return (html, 200, {"Content-Type": "text/html; charset=utf-8",
                            "Content-Disposition": f'attachment; filename="CardioVision_report_A{a.id}.html"'})
    return ok({"report": data})


# -------------------------------------------------------------- dashboard
@api_bp.get("/stats")
def stats():
    total_patients = db.session.query(db.func.count(Patient.id)).scalar() or 0
    counts = dict(db.session.query(AnalysisHistory.status, db.func.count(AnalysisHistory.id))
                  .group_by(AnalysisHistory.status).all())
    recent = AnalysisHistory.query.order_by(AnalysisHistory.analysis_date.desc()).limit(8).all()
    return ok({"total_patients": total_patients, "total_analyses": sum(counts.values()),
               "completed": counts.get("completed", 0), "failed": counts.get("failed", 0),
               "processing": counts.get("processing", 0), "recent": [a.to_dict() for a in recent]})
