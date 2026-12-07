"""Self-learning loop for Feature 1: expert-verified reviews -> local training set -> retraining job -> CANDIDATE model.

Data rules (strict on purpose - unverified feedback must never train a model):
  * only PHOTO observations (video frames may contain inflorescences that were not boxed);
  * only estates whose data_class is in settings.retrain_data_classes (default: real);
  * every detection on the photo has an expert review with image_clear = true and a decisive label, and all
    reviewers of a detection agree on positive/negative;
  * the photo has an observation-level expert check that reports 0 missed inflorescences;
  * positive (Flower) labels: male / female / unsure / dried-or-rotten inflorescence; negative (removed from the
    labels, image area becomes background): not_inflorescence, young_bunch, abnormal_bunch; 'not_sure' -> photo excluded.
  * split by palm (photos without a palm tag: by observation): ~70 % train / 10 % val / 20 % local held-out test.
Nothing is activated automatically: an admin compares the candidate's metrics and activates it.
"""
import hashlib, json, logging, os, subprocess, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from sqlalchemy import select

from .models import Detection, Estate, ModelVersion, Observation, ObservationReview, TrainingJob

log = logging.getLogger("agrinexa.retrain")
POSITIVE = {"male_inflorescence", "female_inflorescence", "inflorescence_unsure", "dried_or_rotten_inflorescence"}
NEGATIVE = {"not_inflorescence", "young_bunch", "abnormal_bunch"}
MIN_IMAGES = int(os.getenv("AGRINEXA_RETRAIN_MIN_IMAGES", "50"))


def _split(key: str):
    h = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) % 100
    return "test" if h < 20 else "val" if h < 30 else "train"


def eligible(db, settings):
    """Return (items, summary). items: (observation, [(box, is_flower)], split)."""
    classes = settings.retrain_data_classes
    obs = db.scalars(select(Observation).join(Estate, Observation.estate_id == Estate.id)
                     .where(Observation.status == "done", Estate.data_class.in_(classes),
                            Observation.data_class.in_(classes))).all()
    other = db.scalars(select(Observation.id).join(Estate, Observation.estate_id == Estate.id)
                       .where(Observation.status == "done",
                              Estate.data_class.not_in(classes) | Observation.data_class.not_in(classes))).all()
    reasons = {f"{'/'.join(sorted({'real', 'demo', 'test'} - set(classes)))} data (not used for training)": len(other),
               "video (not used for training)": 0, "detection without clear expert review": 0, "reviewers disagree": 0,
               "label 'not sure'": 0, "no expert check of missed inflorescences": 0, "expert reported missed inflorescences": 0}
    items = []
    for o in obs:
        if o.media.kind != "image":
            reasons["video (not used for training)"] += 1; continue
        checks = db.scalars(select(ObservationReview).where(ObservationReview.observation_id == o.id)).all()
        if not checks:
            reasons["no expert check of missed inflorescences"] += 1; continue
        if any(c.missed_inflorescences > 0 for c in checks):
            reasons["expert reported missed inflorescences"] += 1; continue
        boxes, ok = [], True
        for d in o.detections:
            revs = [r for r in d.reviews if r.image_clear]
            if not revs:
                reasons["detection without clear expert review"] += 1; ok = False; break
            if any(r.label == "not_sure" for r in revs):
                reasons["label 'not sure'"] += 1; ok = False; break
            kinds = {r.label in POSITIVE for r in revs}
            if len(kinds) > 1:
                reasons["reviewers disagree"] += 1; ok = False; break
            boxes.append(((d.x1, d.y1, d.x2, d.y2), kinds.pop()))
        if not ok:
            continue
        items.append((o, boxes, _split(f"palm{o.palm_id}" if o.palm_id else f"obs{o.id}")))
    summary = {"eligible_images": len(items), "minimum_required": MIN_IMAGES, "ready": len(items) >= MIN_IMAGES,
               "flower_boxes": sum(1 for _, b, _ in items for _, pos in b if pos),
               "rejected_boxes": sum(1 for _, b, _ in items for _, pos in b if not pos),
               "by_split": {s: sum(1 for *_, sp in items if sp == s) for s in ("train", "val", "test")},
               "excluded": {k: v for k, v in reasons.items() if v}, "data_classes": list(classes)}
    return items, summary


def export(items, settings, name):
    """Write YOLO-format images/labels for the local set. Returns the folder."""
    out = settings.data_dir / "datasets" / name
    if out.exists():
        raise FileExistsError(out)
    rows = []
    for o, boxes, sp in items:
        img = cv2.imread(str(settings.data_dir / o.media.path))
        if img is None:
            continue
        h, w = img.shape[:2]
        for sub in ("images", "labels"):
            (out / sub / sp).mkdir(parents=True, exist_ok=True)
        stem = f"obs{o.id:06d}"
        cv2.imwrite(str(out / "images" / sp / f"{stem}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        with open(out / "labels" / sp / f"{stem}.txt", "w", encoding="utf-8") as f:
            for (x1, y1, x2, y2), pos in boxes:
                if pos:
                    f.write(f"0 {((x1 + x2) / 2) / w:.6f} {((y1 + y2) / 2) / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}\n")
        rows.append({"image": f"{stem}.jpg", "split": sp, "observation_id": o.id, "estate": o.estate.name, "block": o.block.code,
                     "palm": o.palm.tag if o.palm else "", "media_sha256": o.media.sha256,
                     "flower_boxes": sum(1 for _, p in boxes if p), "rejected_boxes": sum(1 for _, p in boxes if not p)})
    for sp in ("train", "val", "test"):
        for sub in ("images", "labels"):
            (out / sub / sp).mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps({"created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                                   "rules": __doc__, "images": rows}, indent=1))
    return out


def subprocess_runner(job_id, local_dir, run_name, recipe, settings, status_file):
    """Default runner: the ML pipeline as a separate process (keeps the API responsive)."""
    ml = settings.ml_dir
    cmd = [sys.executable, "-I", "-X", "utf8", str(ml / "retrain_pipeline.py"), "--base", str(settings.base_dataset),
           "--local", str(local_dir), "--runs", str(settings.runs_dir), "--run-name", run_name,
           "--videos", str(settings.d1_videos), "--names", str(settings.d1_video_names), "--recipe", json.dumps(recipe),
           "--status-file", str(status_file)]
    log.info("job %s: %s", job_id, " ".join(cmd))
    return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


class JobManager:
    """Runs at most one retraining job at a time in a background thread and registers the result as a candidate."""

    def __init__(self, sessionmaker, settings, runner=subprocess_runner):
        self.sm, self.s, self.runner = sessionmaker, settings, runner
        self.lock = threading.Lock()

    def busy(self, db):
        return db.scalar(select(TrainingJob.id).where(TrainingJob.status.in_(("queued", "running")))) is not None

    def start(self, job_id, sync=False):
        t = threading.Thread(target=self._run, args=(job_id,), daemon=True, name=f"retrain-{job_id}")
        t.start()
        if sync:
            t.join()

    def _run(self, job_id):
        with self.lock, self.sm() as db:
            job = db.get(TrainingJob, job_id)
            job.status, job.stage = "running", "starting"; db.commit()
            status_file = self.s.data_dir / "datasets" / f"job{job_id}_status.json"
            try:
                code = self.runner(job_id, job.local_dataset, job.run_name, job.recipe, self.s, status_file)
                run_dir = self.s.runs_dir / job.run_name
                if code != 0 or not (run_dir / "model_card.json").exists():
                    raise RuntimeError(f"pipeline failed (exit {code}) - see {self.s.runs_dir / (job.run_name + '.pipeline.log')}")
                card = json.loads((run_dir / "model_card.json").read_text())
                sha = hashlib.sha256((run_dir / "best.pt").read_bytes()).hexdigest()
                ev = json.loads((run_dir / "eval_test.json").read_text()); ct = json.loads((run_dir / "count_test.json").read_text(encoding="utf-8"))
                mv = ModelVersion(feature="feature1", name=f"feature1-flower-{job.run_name}", status="prototype", lifecycle="candidate",
                                  checkpoint_sha256=sha, run_dir=str(run_dir), settings={"recipe": card.get("recipe")},
                                  metrics={"box_ap50": ev["test"]["ap50"], "box_f1": ev["test"]["box"]["f1"],
                                           "image_presence_f1": ev["test"]["image"]["f1"], "tree_count_mae": ct["mae"],
                                           "tree_count_exact": ct["exact_count_accuracy"], "local_holdout": card.get("test_local")},
                                  notes=f"trained by job {job_id} from {card.get('merged_counts')}")
                db.add(mv); db.flush()
                job.status, job.stage, job.model_version_id = "done", "done", mv.id
            except Exception as e:
                log.exception("job %s failed", job_id)
                job.status, job.error = "failed", str(e)[:1000]
                try:
                    job.stage = json.loads(status_file.read_text()).get("stage", job.stage)
                except Exception:
                    pass
            job.finished_at = datetime.now(timezone.utc); db.commit()

    def stage(self, job):
        try:
            return json.loads((self.s.data_dir / "datasets" / f"job{job.id}_status.json").read_text()).get("stage", job.stage)
        except Exception:
            return job.stage
