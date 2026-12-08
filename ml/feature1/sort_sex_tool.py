"""Fast local keyboard UI for sorting extracted flower crops into male / female / other folders.

Keys:
  M = Male inflorescence   -> <dataset>/male/<split>/
  F = Female inflorescence -> <dataset>/female/<split>/
  O = Other / Unclear      -> <dataset>/other/<split>/
  Z / Backspace = Undo last label

Usage:
  C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/sort_sex_tool.py
  Then open http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VALID_CLASSES = ("male", "female", "other")
HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>AgriNexa · Male / Female Flower Sorter</title>
<style>
  body { font-family: system-ui, -apple-system, sans-serif; margin: 0; background: #0f172a; color: #e2e8f0; }
  .wrap { max-width: 1100px; margin: 0 auto; padding: 20px; display: grid; gap: 16px; }
  .top { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
  .stats { display: flex; gap: 10px; flex-wrap: wrap; }
  .pill { background: #1e293b; border: 1px solid #334155; padding: 6px 12px; border-radius: 999px; font-size: 13px; }
  .pill b { color: #fff; }
  .main { display: grid; grid-template-columns: 1.4fr 1fr; gap: 18px; align-items: start; }
  @media (max-width: 820px) { .main { grid-template-columns: 1fr; } }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 16px; display: grid; gap: 12px; }
  .stage { background: #020617; border-radius: 10px; display: grid; place-items: center; min-height: 430px; overflow: hidden; }
  .stage img { max-width: 100%; max-height: 520px; object-fit: contain; image-rendering: auto; }
  .btns { display: grid; gap: 10px; }
  button { cursor: pointer; border: 0; border-radius: 10px; padding: 14px 16px; font-size: 15px; font-weight: 600; display: flex; justify-content: space-between; align-items: center; color: #fff; }
  button kbd { background: rgba(0,0,0,0.3); padding: 3px 8px; border-radius: 6px; font-family: monospace; font-size: 13px; }
  .m { background: #0284c7; } .m:hover { background: #0369a1; }
  .f { background: #16a34a; } .f:hover { background: #15803d; }
  .o { background: #475569; } .o:hover { background: #334155; }
  .u { background: #334155; font-size: 13px; padding: 10px 14px; }
  .guide { font-size: 13px; line-height: 1.5; color: #cbd5e1; border-top: 1px solid #334155; padding-top: 10px; }
  .muted { color: #94a3b8; font-size: 12px; }
  select { background: #0f172a; color: #fff; border: 1px solid #334155; border-radius: 8px; padding: 6px 10px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h2 style="margin:0">AgriNexa · Male / Female Flower Dataset Sorter</h2>
      <div class="muted" id="path-info"></div>
    </div>
    <div style="display:flex;gap:10px;align-items:center">
      <select id="split" onchange="loadState()">
        <option value="all">All splits (diverse tree order)</option>
        <option value="train">train only</option>
        <option value="val">val only</option>
        <option value="test">test only</option>
      </select>
    </div>
  </div>
  <div class="stats" id="stats"></div>
  <div class="main">
    <div class="card">
      <div class="stage" id="stage"><span class="muted">Loading…</span></div>
      <div class="muted" id="meta"></div>
    </div>
    <div class="card">
      <div class="btns">
        <button class="m" onclick="classify('male')"><span>Male Inflorescence (Finger-like spikes)</span><kbd>M</kbd></button>
        <button class="f" onclick="classify('female')"><span>Female Inflorescence (Round &amp; spiny)</span><kbd>F</kbd></button>
        <button class="o" onclick="classify('other')"><span>Other / Young bunch / Unclear</span><kbd>O</kbd></button>
        <button class="u" onclick="undo()"><span>Undo last move</span><kbd>Z / Backspace</kbd></button>
      </div>
      <div class="guide">
        <b>Quick guide:</b><br/>
        • <b>Male (M):</b> Long thin <b>finger-like spikelets</b> (yellow/cream when active, dark brown when dry). Never becomes fruit.<br/>
        • <b>Female (F):</b> Compact <b>oval/round head</b> with <b>spiny bracts</b> &amp; cream/pinkish stigmas.<br/>
        • <b>Other (O):</b> Already tiny shiny black fruits (young bunch), blurry crop, or leaf base.<br/>
        <span class="muted" style="display:block;margin-top:6px">Crops are ordered across all 169 unique trees round-robin, so the first ~200 labels already cover maximum tree diversity.</span>
      </div>
    </div>
  </div>
</div>
<script>
let current = null, busy = false;
async function loadState() {
  const sp = document.getElementById("split").value;
  const r = await fetch("/api/state?split=" + encodeURIComponent(sp));
  const d = await r.json();
  document.getElementById("path-info").textContent = "Dataset folder: " + d.dataset_dir;
  document.getElementById("stats").innerHTML =
    `<span class="pill">Unsorted: <b>${d.counts.unsorted}</b></span>` +
    `<span class="pill" style="border-color:#0284c7">Male: <b>${d.counts.male}</b></span>` +
    `<span class="pill" style="border-color:#16a34a">Female: <b>${d.counts.female}</b></span>` +
    `<span class="pill">Other: <b>${d.counts.other}</b></span>` +
    `<span class="pill">Sorted total: <b>${d.counts.male + d.counts.female}</b> (M+F)</span>`;
  current = d.next;
  const st = document.getElementById("stage");
  if (!current) {
    st.innerHTML = "<div style='padding:24px;text-align:center'><b>All items in this split are sorted!</b><br/><span class='muted'>Run train_sex.py to train the Male/Female classifier.</span></div>";
    document.getElementById("meta").textContent = "";
    return;
  }
  st.innerHTML = `<img src="/img?p=${encodeURIComponent(current.rel_path)}&t=${Date.now()}" alt="flower crop"/>`;
  document.getElementById("meta").textContent = `${current.crop_id} · split: ${current.split} · ${current.crop_w}×${current.crop_h}px · ${current.video}`;
}
async function classify(label) {
  if (!current || busy) return;
  busy = true;
  await fetch("/api/label", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ crop_id: current.crop_id, label }) });
  busy = false;
  loadState();
}
async function undo() {
  if (busy) return;
  busy = true;
  await fetch("/api/undo", { method: "POST" });
  busy = false;
  loadState();
}
window.addEventListener("keydown", (e) => {
  if (e.target.tagName === "SELECT") return;
  const k = e.key.toLowerCase();
  if (k === "m") classify("male");
  else if (k === "f") classify("female");
  else if (k === "o") classify("other");
  else if (k === "z" || e.key === "Backspace") { e.preventDefault(); undo(); }
});
loadState();
</script>
</body>
</html>
"""


class DatasetStore:
    def __init__(self, root: Path):
        self.root = root
        self.manifest_path = root / "manifest.csv"
        self.lock = threading.Lock()
        self.history: list[tuple[str, str]] = []
        with self.manifest_path.open("r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.fields = reader.fieldnames or []
            self.rows = list(reader)
        if self.reconcile():
            self._save()

    def reconcile(self) -> int:
        """Make manifest labels match where each crop file actually is on disk (files may have been moved by hand
        or by an older run whose manifest write was lost). Returns the number of rows corrected."""
        fixed = 0
        for r in self.rows:
            if (self.root / r["rel_path"]).exists():
                continue
            for lab in ("unsorted", *VALID_CLASSES):
                rel = Path(lab) / r["split"] / f"{r['crop_id']}.jpg"
                if (self.root / rel).exists():
                    r["label"], r["rel_path"] = lab, rel.as_posix()
                    fixed += 1
                    break
        return fixed

    def _save(self) -> None:
        tmp = self.manifest_path.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=self.fields)
            w.writeheader()
            w.writerows(self.rows)
        tmp.replace(self.manifest_path)

    def state(self, split: str = "all") -> dict:
        with self.lock:
            counts = {"unsorted": 0, "male": 0, "female": 0, "other": 0}
            nxt = None
            for r in self.rows:
                counts[r["label"]] = counts.get(r["label"], 0) + 1
                if nxt is None and r["label"] == "unsorted" and (split == "all" or r["split"] == split):
                    nxt = r
            return {"dataset_dir": str(self.root), "counts": counts, "next": nxt}

    def set_label(self, crop_id: str, label: str) -> bool:
        if label not in (*VALID_CLASSES, "unsorted"):
            return False
        with self.lock:
            row = next((r for r in self.rows if r["crop_id"] == crop_id), None)
            if row is None or row["label"] == label:
                return False
            src = self.root / row["rel_path"]
            rel_dst = Path(label) / row["split"] / f"{crop_id}.jpg"
            dst = self.root / rel_dst
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists() and src != dst:
                shutil.move(str(src), str(dst))
            self.history.append((crop_id, row["label"]))
            row["label"] = label
            row["rel_path"] = rel_dst.as_posix()
            self._save()
            return True

    def undo(self) -> bool:
        with self.lock:
            if not self.history:
                return False
            crop_id, prev_label = self.history.pop()
            row = next((r for r in self.rows if r["crop_id"] == crop_id), None)
            if row is None:
                return False
            src = self.root / row["rel_path"]
            rel_dst = Path(prev_label) / row["split"] / f"{crop_id}.jpg"
            dst = self.root / rel_dst
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists() and src != dst:
                shutil.move(str(src), str(dst))
            row["label"] = prev_label
            row["rel_path"] = rel_dst.as_posix()
            self._save()
            return True


def make_handler(store: DatasetStore):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _json(self, code: int, payload: dict):
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/":
                raw = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif u.path == "/api/state":
                qs = urllib.parse.parse_qs(u.query)
                sp = qs.get("split", ["all"])[0]
                self._json(200, store.state(sp))
            elif u.path == "/img":
                qs = urllib.parse.parse_qs(u.query)
                rel = qs.get("p", [""])[0]
                fp = (store.root / rel).resolve()
                if not str(fp).startswith(str(store.root.resolve())) or not fp.is_file():
                    self.send_error(404)
                    return
                data = fp.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_error(404)

        def do_POST(self):
            ln = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(ln) or b"{}") if ln else {}
            if self.path == "/api/label":
                ok = store.set_label(str(body.get("crop_id", "")), str(body.get("label", "")))
                self._json(200 if ok else 400, {"ok": ok})
            elif self.path == "/api/undo":
                ok = store.undo()
                self._json(200, {"ok": ok})
            else:
                self.send_error(404)

    return Handler


def main() -> None:
    p = argparse.ArgumentParser(description="Start local Male/Female flower sorting UI.")
    p.add_argument("--dataset", type=Path, default=Path(os.getenv("AGRINEXA_SEX_DATA", "C:/AgriNexaData/datasets/d1_flower_sex_v1")))
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args()
    store = DatasetStore(args.dataset)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(store))
    print(f"AgriNexa Male/Female sorter running at http://127.0.0.1:{args.port} (dataset: {args.dataset})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    main()
