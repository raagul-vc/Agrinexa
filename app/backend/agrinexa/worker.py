"""Background worker: processes Feature 1 observations one at a time (single GPU), never blocks the API."""
import logging, queue, sys, threading, time
from pathlib import Path

import cv2

from . import inference
from .models import Detection, Observation

log = logging.getLogger("agrinexa.worker")

# Stage-2 whole-photo fallback: when Stage-1 finds no box on a PHOTO, a close-up that the sex classifier calls a
# flower (female / male / male_dead, not "other") with at least this probability is saved as one full-frame
# detection, so a close-up filling the frame never silently counts as 0.
WHOLE_FRAME_MIN_PROB = 0.70


class Worker:
    def __init__(self, sessionmaker, settings, detector, model_version_id):
        self.sm, self.s, self.detector, self.mv = sessionmaker, settings, detector, model_version_id
        self.q: queue.Queue[int | None] = queue.Queue()
        self.sex_classifier_getter = lambda: None  # set by main.py -> app.state.sex_classifier (may be None)
        self.thread = threading.Thread(target=self._loop, name="f1-worker", daemon=True)
        if str(settings.ml_dir) not in sys.path:
            sys.path.insert(0, str(settings.ml_dir))
        from count_videos import build_tracks  # ml/feature1/count_videos.py
        self.build_tracks = build_tracks

    def start(self):
        with self.sm() as db:  # re-queue work interrupted by a restart
            for o in db.query(Observation).filter(Observation.status.in_(("queued", "processing"))).all():
                o.status = "queued"; self.q.put(o.id)
            db.commit()
        self.thread.start()

    def submit(self, obs_id: int):
        self.q.put(obs_id)

    def stop(self):
        self.q.put(None)

    def drain(self, timeout=120):
        """Process everything queued synchronously (used by tests)."""
        end = time.time() + timeout
        while not self.q.empty() and time.time() < end:
            item = self.q.get()
            if item is not None:
                self.process(item)

    def _loop(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            self.process(item)

    def _classify(self, det: Detection, crop) -> None:
        clf = self.sex_classifier_getter()
        if clf is None or crop is None:
            return
        r = clf.classify(crop)
        det.predicted_sex, det.predicted_sex_prob = r["top"], r["top_prob"]

    def process(self, obs_id: int):
        t0 = time.time()
        with self.sm() as db:
            o = db.get(Observation, obs_id)
            if o is None or o.status == "done":
                return
            o.status = "processing"; o.error = None
            o.detections.clear(); db.commit()
            try:
                src = str(self.s.data_dir / o.media.path)
                if o.media.kind == "image":
                    img = cv2.imread(src)
                    if img is None:
                        raise ValueError("stored image cannot be read")
                    found = inference.analyse_image(self.detector, img)
                    frames = {0: img}
                else:
                    found, _ = inference.analyse_video(self.detector, src, self.build_tracks)
                    frames = {}
                crop_dir = self.s.crop_dir / str(o.id); crop_dir.mkdir(parents=True, exist_ok=True)
                inference.make_thumb(src, o.media.kind, crop_dir / "thumb.jpg", frame=frames.get(0))  # for lists / dashboards
                for i, d in enumerate(found):
                    fr = frames.get(d["frame_index"])
                    if fr is None:
                        fr = frames[d["frame_index"]] = inference.grab_frame(src, d["frame_index"])
                    crop_rel = (crop_dir / f"{i:03d}.jpg").relative_to(self.s.data_dir).as_posix()
                    crop = inference.crop_with_margin(fr, d["box"]) if fr is not None else None
                    if crop is None or crop.size == 0:
                        raise ValueError(f"could not crop detection {i}")
                    cv2.imwrite(str(self.s.data_dir / crop_rel), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    x1, y1, x2, y2 = d["box"]
                    det = Detection(frame_index=d["frame_index"], track_hits=d["track_hits"],
                                    x1=x1, y1=y1, x2=x2, y2=y2, score=d["score"], crop_path=crop_rel)
                    self._classify(det, crop)
                    o.detections.append(det)
                clf = self.sex_classifier_getter()
                if clf is not None and o.media.kind == "image" and not found:
                    img = frames[0]; r = clf.classify(img)
                    if r["top"] != "other" and r["top_prob"] >= WHOLE_FRAME_MIN_PROB:
                        h, w = img.shape[:2]
                        crop_rel = (crop_dir / "000.jpg").relative_to(self.s.data_dir).as_posix()
                        cv2.imwrite(str(self.s.data_dir / crop_rel), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
                        o.detections.append(Detection(frame_index=0, track_hits=None, x1=0.0, y1=0.0, x2=float(w), y2=float(h),
                                                      score=r["top_prob"], crop_path=crop_rel, predicted_sex=r["top"],
                                                      predicted_sex_prob=r["top_prob"], whole_frame=True))
                sexes = [d.predicted_sex for d in o.detections]
                if clf is not None:
                    o.female_count, o.male_count = sexes.count("female"), sexes.count("male")
                    o.male_dead_count, o.sex_model = sexes.count("male_dead"), clf.info["name"]
                else:
                    o.female_count = o.male_count = o.male_dead_count = o.sex_model = None
                o.flower_count = len(o.detections); o.model_version_id = self.mv; o.status = "done"
            except Exception as e:  # keep the API alive; record the failure on the observation
                log.exception("observation %s failed", obs_id)
                db.rollback(); o = db.get(Observation, obs_id)
                o.status = "failed"; o.error = f"{type(e).__name__}: {e}"[:500]
            o.processing_seconds = round(time.time() - t0, 2)
            db.commit()
            log.info("observation %s -> %s in %.1fs", obs_id, o.status, o.processing_seconds)
