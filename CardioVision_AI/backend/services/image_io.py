"""Medical image reading (SimpleITK), summary info, NIfTI writing and preview rendering."""
import logging
from pathlib import Path

import numpy as np
import SimpleITK as sitk
from PIL import Image

log = logging.getLogger("cardiovision.image")


class DicomError(ValueError):
    """No valid DICOM series / unsupported image (HTTP 422)."""


def load_dicom_series(root: Path):
    """Find the largest valid DICOM series under root. Returns (sitk.Image float32, meta dict)."""
    reader = sitk.ImageSeriesReader()
    dirs = {p.parent for p in root.rglob("*") if p.is_file()}
    candidates = []
    for d in dirs:
        try:
            ids = reader.GetGDCMSeriesIDs(str(d)) or []
        except Exception:
            ids = []
        for sid in ids:
            names = reader.GetGDCMSeriesFileNames(str(d), sid)
            if names:
                candidates.append((len(names), sid, names))
    if not candidates:
        raise DicomError("No valid DICOM series found. Upload a ZIP/folder containing DICOM CT slices.")
    candidates.sort(key=lambda c: c[0], reverse=True)
    n, sid, names = candidates[0]
    try:
        reader.SetFileNames(names)
        img = reader.Execute()
    except Exception as exc:
        raise DicomError(f"The DICOM series could not be read: {exc}")
    if img.GetDimension() != 3:
        raise DicomError("Unsupported image: expected a 3D CT series.")
    if img.GetNumberOfComponentsPerPixel() != 1:
        raise DicomError("Unsupported image: colour/multi-component DICOM is not supported.")
    img = sitk.Cast(img, sitk.sitkFloat32)
    return img, {"series_uid": sid, "series_files": n, "series_found": len(candidates)}


def image_info(img: sitk.Image, meta: dict) -> dict:
    arr = sitk.GetArrayViewFromImage(img)
    return {
        "dimensions_xyz": list(img.GetSize()),
        "number_of_slices": int(img.GetSize()[2]),
        "spacing_mm_xyz": [round(s, 4) for s in img.GetSpacing()],
        "origin": [round(o, 3) for o in img.GetOrigin()],
        "intensity_min": float(arr.min()), "intensity_max": float(arr.max()),
        **meta,
    }


def write_mask_nifti(mask_zyx: np.ndarray, reference: sitk.Image, out_path: Path):
    """Write the mask preserving spacing, origin and direction of the source CT."""
    out = sitk.GetImageFromArray(mask_zyx.astype(np.uint8))
    out.CopyInformation(reference)
    sitk.WriteImage(out, str(out_path), useCompression=True)


def write_preview(vol_zyx: np.ndarray, mask_zyx: np.ndarray, out_path: Path) -> int:
    """Save a PNG overlay (mask in red) of the slice with the largest mask area. Returns slice index."""
    sums = mask_zyx.reshape(mask_zyx.shape[0], -1).sum(axis=1)
    idx = int(np.argmax(sums)) if sums.max() > 0 else mask_zyx.shape[0] // 2
    sl = vol_zyx[idx].astype(np.float32)
    lo, hi = np.percentile(sl, [1, 99])
    g = np.clip((sl - lo) / (hi - lo + 1e-6), 0, 1)
    rgb = np.stack([g, g, g], axis=-1)
    m = mask_zyx[idx].astype(bool)
    rgb[m] = 0.55 * rgb[m] + 0.45 * np.array([1.0, 0.15, 0.2])
    Image.fromarray((rgb * 255).astype(np.uint8)).save(out_path)
    return idx
