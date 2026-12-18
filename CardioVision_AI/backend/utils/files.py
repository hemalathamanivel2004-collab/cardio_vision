"""Safe upload handling: validation, secure names, zip extraction without path traversal."""
import shutil
import uuid
import zipfile
from pathlib import Path

from werkzeug.utils import secure_filename


class UploadError(ValueError):
    """User-facing upload problem (HTTP 400)."""


def new_workdir(upload_root: Path) -> Path:
    d = upload_root / uuid.uuid4().hex
    d.mkdir(parents=True, exist_ok=False)
    return d


def cleanup(path: Path):
    shutil.rmtree(path, ignore_errors=True)


def save_uploads(file_storages, workdir: Path, allowed_ext, max_zip_files, max_unzipped_mb) -> int:
    """Save uploaded files into workdir. Expands ZIPs safely. Returns number of files stored."""
    files = [f for f in file_storages if f and f.filename]
    if not files:
        raise UploadError("No file was selected. Choose a ZIP archive or a set of DICOM files.")
    count = 0
    for i, fs in enumerate(files):
        original = fs.filename.replace("\\", "/").split("/")[-1]
        ext = Path(original).suffix.lower()
        if ext not in allowed_ext:
            raise UploadError(f"Unsupported file type '{ext or 'unknown'}' ({original}). "
                              "Upload a .zip archive or DICOM (.dcm) files.")
        if original in ("", ".DS_Store") or original.startswith("._"):
            continue
        safe = secure_filename(original) or f"slice_{i:05d}"
        target = workdir / f"{i:05d}_{safe}"
        fs.save(target)
        if ext == ".zip":
            count += _extract_zip(target, workdir / f"zip_{i:03d}", max_zip_files, max_unzipped_mb)
            target.unlink(missing_ok=True)
        else:
            count += 1
    if count == 0:
        raise UploadError("The upload contained no usable files.")
    return count


def _extract_zip(zip_path: Path, dest: Path, max_files: int, max_mb: int) -> int:
    if not zipfile.is_zipfile(zip_path):
        raise UploadError("The uploaded ZIP archive is invalid or corrupted.")
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    n, total = 0, 0
    with zipfile.ZipFile(zip_path) as zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        if len(members) > max_files:
            raise UploadError(f"ZIP contains too many files ({len(members)}). Limit is {max_files}.")
        for m in members:
            name = m.filename.replace("\\", "/")
            if name.startswith("__MACOSX/") or Path(name).name in (".DS_Store",) or Path(name).name.startswith("._"):
                continue
            total += m.file_size
            if total > max_mb * 1024 * 1024:
                raise UploadError(f"ZIP expands beyond the {max_mb} MB safety limit.")
            out = (dest / name).resolve()
            if dest_resolved not in out.parents:  # zip-slip / path traversal guard
                raise UploadError("ZIP contains unsafe file paths and was rejected.")
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
    if n == 0:
        raise UploadError("The ZIP archive is empty.")
    return n
