"""Container entrypoint: optionally fetches a runtime data tarball into AGRINEXA_DATA_DIR, then launches uvicorn."""
from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path

import httpx


def _maybe_fetch_bundle(data_dir: Path) -> None:
    url = os.getenv("AGRINEXA_DATA_BUNDLE_URL", "").strip()
    db_path = data_dir / "agrinexa.db"
    if not url or db_path.exists():
        return
    data_dir.mkdir(parents=True, exist_ok=True)
    headers = {}
    tok = os.getenv("AGRINEXA_DATA_BUNDLE_TOKEN", "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    print(f"Downloading AgriNexa data bundle into {data_dir} ...", flush=True)
    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=180.0) as resp:
            resp.raise_for_status()
            with tmp_path.open("wb") as out:
                for chunk in resp.iter_bytes(1 << 16):
                    out.write(chunk)
        with tarfile.open(tmp_path, "r:gz") as tf:
            tf.extractall(data_dir, filter="data")
        print("Bundle extracted cleanly.", flush=True)
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> None:
    data_dir = Path(os.getenv("AGRINEXA_DATA_DIR", "/data"))
    _maybe_fetch_bundle(data_dir)
    port = os.getenv("PORT", "8600")
    os.execvp(
        "uvicorn",
        ["uvicorn", "--app-dir", "app/backend", "agrinexa.main:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
