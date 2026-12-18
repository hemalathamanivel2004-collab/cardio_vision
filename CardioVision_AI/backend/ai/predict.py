"""Model loading and slice-wise inference. Never fabricates output: failures raise ModelError."""
import json
import logging
import threading
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from backend.ai.unet import UNet2D

log = logging.getLogger("cardiovision.ai")


class ModelError(RuntimeError):
    """Model files missing, incompatible, or inference failed."""


def _read_json(path: Path, required: bool):
    if not path.exists():
        if required:
            raise ModelError(f"Missing configuration file: models/{path.name}")
        return {}
    try:
        return json.loads(path.read_text())
    except ValueError as exc:
        raise ModelError(f"models/{path.name} is not valid JSON: {exc}")


def _first(cfg: dict, keys, default=None):
    for k in keys:
        if k in cfg and cfg[k] is not None:
            return cfg[k]
    return default


class Predictor:
    """Singleton-style wrapper holding the loaded U-Net and preprocessing settings."""

    def __init__(self, models_dir: Path):
        self.models_dir = Path(models_dir)
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model_cfg = _read_json(self.models_dir / "model_config.json", required=True)
        self.pre_cfg = _read_json(self.models_dir / "preprocessing_config.json", required=True)

        size = _first(self.model_cfg, ["image_size", "img_size", "input_size"]) or \
            _first(self.pre_cfg, ["image_size", "img_size", "input_size", "target_size"], 256)
        self.size = (int(size[0]), int(size[1])) if isinstance(size, (list, tuple)) else (int(size), int(size))
        self.base_channels = int(_first(self.model_cfg, ["base_channels", "base_ch", "features"], 16))
        self.in_channels = int(_first(self.model_cfg, ["in_channels", "input_channels"], 1))
        self.out_channels = int(_first(self.model_cfg, ["out_channels", "num_classes", "output_channels"], 1))

        clip = _first(self.pre_cfg, ["clip_range", "intensity_range", "hu_window", "window"])
        if clip is None:
            lo = _first(self.pre_cfg, ["clip_min", "hu_min", "window_min", "min_hu"])
            hi = _first(self.pre_cfg, ["clip_max", "hu_max", "window_max", "max_hu"])
            clip = [lo, hi] if lo is not None and hi is not None else None
        self.clip = [float(clip[0]), float(clip[1])] if clip else None
        self.norm = str(_first(self.pre_cfg, ["normalization", "normalisation", "norm"], "minmax")).lower()
        self.mean = _first(self.pre_cfg, ["mean"])
        self.std = _first(self.pre_cfg, ["std"])

        self.model = self._load_weights()

    # ------------------------------------------------------------------ model
    def _load_weights(self):
        weights = self.models_dir / "best_model.pth"
        if not weights.exists():
            raise ModelError("Trained weights not found: copy best_model.pth into the models/ directory.")
        model = UNet2D(self.in_channels, self.out_channels, self.base_channels)
        try:
            ckpt = torch.load(weights, map_location=self.device, weights_only=False)
        except Exception as exc:
            raise ModelError(f"Could not read best_model.pth: {exc}")
        state = ckpt
        if isinstance(ckpt, dict):
            for key in ("model_state_dict", "state_dict", "model"):
                if key in ckpt and isinstance(ckpt[key], dict):
                    state = ckpt[key]
                    break
        if not isinstance(state, dict):
            raise ModelError("best_model.pth does not contain a state_dict.")
        state = {k.replace("module.", "", 1) if k.startswith("module.") else k: v for k, v in state.items()}
        try:
            model.load_state_dict(state, strict=True)
        except RuntimeError as exc:
            msg = str(exc)
            raise ModelError(
                "best_model.pth is incompatible with backend/ai/unet.py (layer names or shapes differ). "
                "Copy your training U-Net class into backend/ai/unet.py as 'UNet2D'. Details: " + msg[:600]
            )
        model.to(self.device).eval()
        log.info("Model loaded on %s (size=%s, base_channels=%d)", self.device, self.size, self.base_channels)
        return model

    # ---------------------------------------------------------- preprocessing
    def preprocess_volume(self, vol: np.ndarray) -> np.ndarray:
        """vol: (Z,Y,X) float32 -> normalised float32 (same shape), using the training configuration."""
        v = vol.astype(np.float32, copy=True)
        if self.clip:
            np.clip(v, self.clip[0], self.clip[1], out=v)
        if self.norm in ("zscore", "z-score", "standardize", "standard"):
            mean = float(self.mean) if self.mean is not None else float(v.mean())
            std = float(self.std) if self.std is not None else float(v.std())
            v = (v - mean) / (std + 1e-8)
        elif self.norm in ("none", "raw"):
            pass
        else:  # min-max to [0, 1]
            lo, hi = (self.clip if self.clip else (float(v.min()), float(v.max())))
            v = (v - lo) / (hi - lo + 1e-8)
        return v

    # -------------------------------------------------------------- inference
    @torch.no_grad()
    def predict_volume(self, vol: np.ndarray, threshold: float, batch_size: int = 8):
        """Return (binary_mask uint8 (Z,Y,X), probability-free stats). Output is at the ORIGINAL in-plane size."""
        if vol.ndim != 3:
            raise ModelError(f"Expected a 3D volume (slices, rows, cols); got shape {vol.shape}.")
        z, h, w = vol.shape
        norm = self.preprocess_volume(vol)
        mask = np.zeros((z, h, w), dtype=np.uint8)
        try:
            for s in range(0, z, batch_size):
                chunk = torch.from_numpy(norm[s:s + batch_size]).unsqueeze(1).to(self.device)  # B,1,H,W
                x = F.interpolate(chunk, size=self.size, mode="bilinear", align_corners=False)
                if self.in_channels > 1:
                    x = x.repeat(1, self.in_channels, 1, 1)
                prob = torch.sigmoid(self.model(x)[:, :1])
                prob = F.interpolate(prob, size=(h, w), mode="bilinear", align_corners=False)
                mask[s:s + batch_size] = (prob[:, 0] >= threshold).cpu().numpy().astype(np.uint8)
        except Exception as exc:
            raise ModelError(f"Inference failed: {exc}")
        return mask

    def info(self):
        return {
            "architecture": "2D U-Net", "input_size": list(self.size), "base_channels": self.base_channels,
            "in_channels": self.in_channels, "out_channels": self.out_channels,
            "device": str(self.device), "normalization": self.norm, "clip_range": self.clip,
        }


_lock = threading.Lock()
_predictor = None


def get_predictor(models_dir: Path) -> Predictor:
    global _predictor
    with _lock:
        if _predictor is None:
            _predictor = Predictor(models_dir)
        return _predictor


def reset_predictor():
    global _predictor
    with _lock:
        _predictor = None
