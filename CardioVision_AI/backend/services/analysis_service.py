"""Pipeline: validate -> store upload -> read DICOM -> U-Net inference -> NIfTI -> DB record."""
import json
import logging
import time
import uuid
from pathlib import Path

import SimpleITK as sitk
from flask import current_app

from backend.ai.predict import ModelError, get_predictor
from backend.services import image_io
from backend.utils.files import UploadError, cleanup, new_workdir, save_uploads
from database import AnalysisHistory, db

log = logging.getLogger("cardiovision.analysis")


def run_analysis(patient, file_storages, threshold: float):
    """Run a full analysis. Returns the AnalysisHistory record (status completed or failed).
    Raises UploadError only for problems detected before a record is created."""
    cfg = current_app.config
    files = [f for f in file_storages if f and f.filename]
    if not files:
        raise UploadError("No file was selected. Choose a ZIP archive or a set of DICOM files.")
    if not 0.0 <= threshold <= 1.0:
        raise UploadError("Threshold must be between 0 and 1.")

    rec = AnalysisHistory(patient_id=patient.patient_id, status="processing", threshold=threshold,
                          model_name=cfg["MODEL_NAME"])
    db.session.add(rec)
    db.session.commit()

    workdir = None
    t0 = time.time()
    try:
        workdir = new_workdir(cfg["UPLOAD_DIR"])
        n_files = save_uploads(files, workdir, cfg["ALLOWED_EXTENSIONS"], cfg["MAX_ZIP_FILES"], cfg["MAX_UNZIPPED_MB"])
        log.info("Analysis %s: %d file(s) stored", rec.id, n_files)

        img, meta = image_io.load_dicom_series(workdir)
        info = image_io.image_info(img, meta)
        rec.image_info = json.dumps(info)
        db.session.commit()

        predictor = get_predictor(cfg["MODELS_DIR"])
        vol = sitk.GetArrayFromImage(img)  # (Z, Y, X)
        mask = predictor.predict_volume(vol, rec.threshold, cfg["INFERENCE_BATCH_SIZE"])

        tag = uuid.uuid4().hex[:8]
        out_name = f"seg_{patient.patient_id}_A{rec.id}_{tag}.nii.gz"
        prev_name = f"preview_{patient.patient_id}_A{rec.id}_{tag}.png"
        image_io.write_mask_nifti(mask, img, cfg["RESULTS_DIR"] / out_name)
        slice_idx = image_io.write_preview(vol, mask, cfg["RESULTS_DIR"] / prev_name)

        sx, sy, sz = img.GetSpacing()
        voxels = int(mask.sum())
        stats = {  # computed directly from the model mask - not model output itself
            "segmented_voxels": voxels,
            "segmented_volume_mm3": round(voxels * sx * sy * sz, 2),
            "slices_with_segmentation": int((mask.reshape(mask.shape[0], -1).sum(axis=1) > 0).sum()),
            "preview_slice_index": slice_idx,
            "processing_seconds": round(time.time() - t0, 2),
        }
        rec.output_file, rec.preview_file = out_name, prev_name
        rec.result_stats = json.dumps(stats)
        rec.status, rec.error_message = "completed", None
        db.session.commit()
        rec.http_status = 201
        log.info("Analysis %s completed in %.1fs", rec.id, stats["processing_seconds"])
    except Exception as exc:
        db.session.rollback()
        rec = db.session.get(AnalysisHistory, rec.id)
        rec.status = "failed"
        rec.error_message = str(exc)[:1000]
        rec.output_file = None
        db.session.commit()
        rec.http_status = (400 if isinstance(exc, UploadError) else 422 if isinstance(exc, image_io.DicomError)
                           else 503 if isinstance(exc, ModelError) else 500)
        log.warning("Analysis %s failed: %s", rec.id, exc, exc_info=not isinstance(
            exc, (UploadError, image_io.DicomError, ModelError)))
    finally:
        if workdir and not cfg["KEEP_UPLOADS"]:
            cleanup(workdir)
    return rec


def delete_analysis_files(rec: AnalysisHistory):
    results = Path(current_app.config["RESULTS_DIR"])
    for name in (rec.output_file, rec.preview_file):
        if name:
            (results / Path(name).name).unlink(missing_ok=True)
