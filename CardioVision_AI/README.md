# CardioVision AI

AI-based cardiovascular CT image segmentation and decision-support prototype (Flask + PostgreSQL + PyTorch 2D U-Net + SimpleITK).

> **Experimental academic project.** Not clinically validated, not a diagnostic medical device. It does not detect or diagnose coronary artery disease. Segmentations are raw model output.

## 1. Modules
| # | Module | URL |
|---|--------|-----|
| 1 | Dashboard (DB-backed stats, recent analyses, system status) | `/` |
| 2 | Patient management (add/search/view/edit/delete) | `/patients` |
| 3 | CT upload (ZIP / DICOM files / DICOM folder, validation, image info) | `/analysis` |
| 4 | AI segmentation (U-Net, threshold, NIfTI output) | `POST /api/predict` |
| 5 | Results and reports (preview, NIfTI download, HTML report) | `/reports`, `/reports/<id>` |
| 6 | Analysis history (filter by patient ID, date, status) | `/history` |
| + | About project / About model | `/about`, `/about-model` |

## 2. Project structure
```
CardioVision_AI/
  app.py  config.py  database.py  requirements.txt  .env.example
  gunicorn.conf.py  Procfile  render.yaml  setup_mac.sh
  backend/
    routes/    api.py (REST) , pages.py (HTML)
    services/  analysis_service.py (pipeline) , image_io.py (SimpleITK, NIfTI, preview)
    ai/        unet.py (architecture) , predict.py (loading + inference)
    utils/     files.py (safe uploads, zip-slip guard) , validators.py
  models/      best_model.pth  last_checkpoint.pth  model_config.json  preprocessing_config.json
  templates/  static/{css,js,images}  uploads/  results/  logs/  tests/
```
Architecture: `Browser -> Flask routes -> analysis_service -> image_io (SimpleITK) -> Predictor (PyTorch) -> NIfTI file + PostgreSQL record`.

## 3. Install and run locally (macOS)
1. Install Python 3.11 and PostgreSQL (`brew install python@3.11 postgresql@16 && brew services start postgresql@16`).
2. Create the database: `createdb cardiovision` (or in psql: `CREATE DATABASE cardiovision;`).
3. In the project folder: `bash setup_mac.sh` then `source venv/bin/activate`.
4. Edit `.env` (copy of `.env.example`): set `DB_USER`, `DB_PASSWORD` (on Homebrew your macOS username with an empty password often works), `SECRET_KEY`.
5. **Copy your trained files into `models/`** (section 5).
6. Run `python app.py` and open http://127.0.0.1:5000. Tables are created automatically.
7. Check http://127.0.0.1:5000/api/health: `database: connected` and `model: loaded`.

## 4. Environment variables
`DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD DB_SSLMODE SECRET_KEY` (required). Optional: `DATABASE_URL` (overrides DB_*), `DEFAULT_THRESHOLD` (0.5), `MAX_UPLOAD_MB` (500), `KEEP_UPLOADS` (false), `INFERENCE_BATCH_SIZE` (8).

## 5. Model integration (IMPORTANT)
Copy into `models/` without renaming: `best_model.pth`, `last_checkpoint.pth`, `model_config.json`, `preprocessing_config.json`. The two JSON files shipped here are **templates**: overwrite them with the ones exported from your training notebook.

* `preprocessing_config.json` keys understood: `image_size`; `clip_min`/`clip_max` (also `hu_min/hu_max`, `window_min/window_max`, or `clip_range:[lo,hi]`); `normalization` = `minmax` | `zscore` | `none`; optional `mean`, `std`. Make sure it reproduces your training preprocessing exactly.
* `model_config.json` keys: `image_size` (256), `base_channels` (16), `in_channels` (1), `out_channels` (1).
* **Architecture must match the weights.** `backend/ai/unet.py` holds a standard 2D U-Net (base 16). Weights are loaded with `strict=True`. If `/api/health` shows "incompatible", paste the U-Net class from your training notebook into `backend/ai/unet.py` and keep the class name `UNet2D(in_channels, out_channels, base_channels)`. Do not retrain, and never use untrained weights: the app refuses to run without valid weights.
* Optional `models/evaluation_metrics.json` (your real results) is displayed on About Model. Without it, no metrics are shown.
* **Backup / export:** keep copies of `best_model.pth`, `last_checkpoint.pth` and both JSON files in cloud storage or Git LFS. Commit weights only if the repo is private.

## 6. REST API
| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | DB + model status |
| GET | `/api/stats` | Dashboard numbers |
| GET/POST | `/api/patients` | List (`?q=`) / create `{name, age, gender, patient_id?}` |
| GET/PUT/DELETE | `/api/patients/<patient_id>` | Detail + history / update / delete (cascades) |
| POST | `/api/predict` | multipart: `patient_id`, `threshold`, `files` (ZIP or DICOM files) |
| GET | `/api/analysis-history` | Filters: `patient_id, date_from, date_to, status` |
| GET/DELETE | `/api/analysis-history/<id>` | Detail / delete |
| GET | `/api/analysis-history/<id>/download` | NIfTI mask (.nii.gz) |
| GET | `/api/analysis-history/<id>/preview` | PNG overlay |
| GET | `/api/reports/<id>` | Report JSON (`?download=1` for HTML file) |

Responses: `{"success": true, ...}` or `{"success": false, "error": "..."}` with 400 (bad input), 404, 409 (duplicate ID), 413 (too large), 422 (no valid DICOM), 503 (model/DB unavailable).

## 7. Database schema
`patients(id, patient_id UNIQUE, name, age, gender, created_at)`
`analysis_history(id, patient_id FK -> patients.patient_id ON DELETE CASCADE, analysis_date, status [processing|completed|failed], threshold, output_file, error_message, created_at)` plus supporting columns `image_info`, `result_stats` (JSON text), `preview_file`, `model_name`.
An analysis is marked `completed` only after the NIfTI file is written; any exception marks it `failed` with `error_message`.

## 8. Testing
```
source venv/bin/activate
python tests/test_workflow.py
```
Covers: health, patient CRUD/validation, invalid ZIP / non-DICOM / zip-slip rejection, a synthetic DICOM series through the full pipeline, geometry of the NIfTI output, history, stats, report, cascade delete. The test uses a **throwaway randomly-initialised model** only to test plumbing; it says nothing about segmentation quality.
Manual check with your real model: Add Patient -> New analysis (upload a DICOM ZIP) -> wait for completion -> Results -> download NIfTI and open it in 3D Slicer/ITK-SNAP over the CT -> History.

## 9. Deployment
**Neon (database):** create a project, copy host/user/password/db name. Set `DB_SSLMODE=require`.
**Render:**
1. Push this folder to a private GitHub repo (include `models/`; weights are typically 1-30 MB for base-16 U-Net).
2. New > Blueprint (uses `render.yaml`) or New > Web Service: build `pip install -r requirements.txt`, start `gunicorn app:app -c gunicorn.conf.py`.
3. Set env vars `DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD DB_SSLMODE=require SECRET_KEY`.
4. Open `/api/health` after deploy.

Notes: Render's disk is ephemeral, so `results/` files vanish on redeploy; attach a Render Disk mounted at `/opt/render/project/src/results` (and `uploads`) for persistence. Torch needs about 2 GB RAM; the free plan may crash. Inference runs inside the request (timeout 900 s); keep volumes to a few hundred slices on small instances.

## 10. Security notes
Extension whitelist, size limit, `secure_filename`, UUID work folders, zip-slip and zip-bomb limits, results served only through ID-checked routes (never from `static/`), secrets only from env vars, uploads deleted after analysis (`KEEP_UPLOADS=false`). There is no user login: add authentication before exposing real data publicly. Use test/anonymised data only.

## 11. Limitations and future work
Axial slice-wise 2D inference (no 3D context); first DICOM series found with the most slices is used; synchronous processing (a task queue such as Celery/RQ would suit larger loads); no authentication/roles; no 3D viewer; metrics shown only if you supply real evaluation data; not clinically validated.
