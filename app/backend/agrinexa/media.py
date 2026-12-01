"""Upload handling: streamed save with size limit, SHA-256, content validation by actually decoding."""
import hashlib, os, uuid
from datetime import datetime, timezone
from pathlib import Path

import cv2

IMAGE_EXT = {".jpg", ".jpeg", ".png"}
VIDEO_EXT = {".mp4", ".mov"}


class UploadError(ValueError):
    pass


def save_upload(fileobj, original_name: str, media_dir: Path, data_dir: Path, max_bytes: int, max_video_s: int):
    ext = Path(original_name or "").suffix.lower()
    if ext in IMAGE_EXT:
        kind = "image"
    elif ext in VIDEO_EXT:
        kind = "video"
    else:
        raise UploadError(f"unsupported file type '{ext or 'none'}' - use JPG, PNG, MP4 or MOV")
    sub = media_dir / datetime.now(timezone.utc).strftime("%Y/%m")
    sub.mkdir(parents=True, exist_ok=True)
    dest = sub / f"{uuid.uuid4().hex}{ext}"
    h = hashlib.sha256(); size = 0
    try:
        with open(dest, "wb") as out:
            while chunk := fileobj.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise UploadError(f"file larger than {max_bytes // (1024 * 1024)} MB")
                h.update(chunk); out.write(chunk)
        if size == 0:
            raise UploadError("file is empty")
        meta = _probe(dest, kind)
        if kind == "video" and meta["duration_s"] and meta["duration_s"] > max_video_s:
            raise UploadError(f"video longer than {max_video_s} s - please upload one tree per video")
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return {"kind": kind, "original_name": os.path.basename(original_name)[:256],
            "path": dest.relative_to(data_dir).as_posix(), "sha256": h.hexdigest(), "size_bytes": size, **meta}


def _probe(path: Path, kind: str):
    if kind == "image":
        img = cv2.imread(str(path))
        if img is None:
            raise UploadError("the file is not a readable image")
        h, w = img.shape[:2]
        if min(h, w) < 64:
            raise UploadError("image too small (minimum 64 px)")
        return {"width": w, "height": h, "duration_s": None, "frames": None}
    cap = cv2.VideoCapture(str(path))
    ok, fr = cap.read() if cap.isOpened() else (False, None)
    if not ok:
        cap.release(); raise UploadError("the file is not a readable video")
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0); fps = cap.get(cv2.CAP_PROP_FPS) or 0
    cap.release()
    h, w = fr.shape[:2]
    return {"width": w, "height": h, "frames": frames, "duration_s": round(frames / fps, 2) if fps else None}
