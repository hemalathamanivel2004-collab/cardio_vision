"""End-to-end plumbing test (uses SQLite + a *randomly initialised throwaway* model created in a temp dir).
It verifies the application workflow only. It says NOTHING about segmentation quality.
Run:  python tests/test_workflow.py
"""
import io, json, os, sys, tempfile, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
tmp = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = f"sqlite:///{tmp/'test.db'}"

import numpy as np, SimpleITK as sitk, torch
from backend import create_app
from backend.ai.predict import reset_predictor
from backend.ai.unet import UNet2D

(tmp / "models").mkdir()
torch.save(UNet2D(1, 1, 16).state_dict(), tmp / "models" / "best_model.pth")
(tmp / "models" / "model_config.json").write_text(json.dumps({"image_size": 256, "base_channels": 16}))
(tmp / "models" / "preprocessing_config.json").write_text(json.dumps({"image_size": 256, "clip_min": -200, "clip_max": 600, "normalization": "minmax"}))

app = create_app({"MODELS_DIR": tmp / "models", "UPLOAD_DIR": tmp / "up", "RESULTS_DIR": tmp / "res", "TESTING": True,
                  "SQLALCHEMY_DATABASE_URI": os.environ["DATABASE_URL"], "SQLALCHEMY_ENGINE_OPTIONS": {}})
reset_predictor()
c = app.test_client()


def make_dicom_zip(n=6, shape=(64, 80)):
    d = tmp / "dcm"; d.mkdir(exist_ok=True)
    w = sitk.ImageFileWriter(); w.KeepOriginalImageUIDOn()
    for i in range(n):
        arr = (np.random.rand(*shape) * 800 - 200).astype(np.int16)
        im = sitk.GetImageFromArray(arr); im.SetSpacing((0.7, 0.7)); im.SetOrigin((0, 0, float(i) * 1.5))
        for k, v in {"0008|0060": "CT", "0020|000e": "1.2.3.4.5.6", "0020|000d": "1.2.3.4.5", "0020|0013": str(i + 1),
                     "0020|0032": f"0\\0\\{i*1.5}", "0020|0037": "1\\0\\0\\0\\1\\0", "0028|0030": "0.7\\0.7", "0018|0050": "1.5",
                     "0008|0018": f"1.2.3.4.5.6.{i}", "0010|0020": "TEST"}.items():
            im.SetMetaData(k, v)
        w.SetFileName(str(d / f"s{i:03d}.dcm")); w.Execute(im)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in sorted(d.glob("*.dcm")): z.write(f, f"series/{f.name}")
    buf.seek(0); return buf


r = c.get("/api/health"); print("health:", r.json); assert r.status_code == 200 and r.json["model"] == "loaded"
for page in ["/", "/patients", "/analysis", "/reports", "/history", "/about", "/about-model"]:
    assert c.get(page).status_code == 200, page
r = c.post("/api/patients", json={"name": "Test Patient", "age": 55, "gender": "male"}); assert r.status_code == 201, r.json
pid = r.json["patient"]["patient_id"]; print("patient:", pid)
assert c.post("/api/patients", json={"name": "", "age": 999, "gender": "x"}).status_code == 400
assert c.get(f"/api/patients?q={pid[:5]}").json["count"] == 1
assert c.put(f"/api/patients/{pid}", json={"age": 56}).json["patient"]["age"] == 56
assert c.get(f"/api/patients/{pid}/").status_code in (200, 404)

# error paths
assert c.post("/api/predict", data={"patient_id": pid}).status_code == 400
r = c.post("/api/predict", data={"patient_id": pid, "files": (io.BytesIO(b"notzip"), "bad.zip")}); print("bad zip:", r.status_code, r.json["error"]); assert r.status_code == 400
r = c.post("/api/predict", data={"patient_id": pid, "files": (io.BytesIO(b"x"), "a.exe")}); assert r.status_code == 400
r = c.post("/api/predict", data={"patient_id": pid, "files": (io.BytesIO(b"hello"), "x.dcm")}); print("not dicom:", r.status_code, r.json["error"]); assert r.status_code == 422
# zip slip
evil = io.BytesIO()
with zipfile.ZipFile(evil, "w") as z: z.writestr("../../evil.txt", "x")
evil.seek(0); r = c.post("/api/predict", data={"patient_id": pid, "files": (evil, "evil.zip")}); print("zip-slip:", r.status_code, r.json["error"]); assert r.status_code == 400

# success path
r = c.post("/api/predict", data={"patient_id": pid, "threshold": "0.5", "files": (make_dicom_zip(), "ct.zip")}, content_type="multipart/form-data")
print("predict:", r.status_code, r.json.get("message") or r.json.get("error")); assert r.status_code == 201, r.json
aid = r.json["analysis"]["analysis_id"]; info = r.json["analysis"]["image_info"]; print("info:", info)
dl = c.get(f"/api/analysis-history/{aid}/download"); assert dl.status_code == 200
nii = tmp / "out.nii.gz"; nii.write_bytes(dl.data)
m = sitk.ReadImage(str(nii)); print("mask:", m.GetSize(), m.GetSpacing(), m.GetOrigin())
assert m.GetSize() == tuple(info["dimensions_xyz"]) and abs(m.GetSpacing()[0] - 0.7) < 1e-3
assert c.get(f"/api/analysis-history/{aid}/preview").status_code == 200
assert c.get(f"/api/reports/{aid}").json["report"]["analysis"]["status"] == "completed"
assert b"Disclaimer" in c.get(f"/api/reports/{aid}?download=1").data
h = c.get(f"/api/analysis-history?patient_id={pid}").json; print("history rows:", h["count"])
assert h["count"] == 5 and {a["status"] for a in h["analyses"]} == {"completed", "failed"}
s = c.get("/api/stats").json; print("stats:", {k: s[k] for k in ("total_patients", "total_analyses", "completed", "failed")})
assert s["completed"] == 1 and s["failed"] == 4 and s["processing"] == 0
assert c.get("/api/analysis-history?date_from=2000-01-01&date_to=2100-01-01").json["count"] == 5
assert c.delete(f"/api/patients/{pid}").status_code == 200 and c.get("/api/stats").json["total_analyses"] == 0
assert not list((tmp / "res").glob("*"))
print("ALL TESTS PASSED")
