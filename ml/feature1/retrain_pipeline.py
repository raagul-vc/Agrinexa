"""AgriNexa Feature 1 - retraining pipeline (the "self-learning loop").

Input: the base dataset (D1, frozen splits) + a LOCAL dataset exported by the app from expert-verified reviews
(images/<split>, labels/<split>, manifest.csv; splits grouped by palm). Steps:
  1. merge: train = base train + local train, val = base val + local val, test = base test (unchanged)
  2. train (recipe from --recipe JSON, single-class Flower)
  3. evaluate on the fixed base test set (evaluate.py) and count videos (count_videos.py) - comparable with
     every earlier model
  4. evaluate on the LOCAL held-out test split (eval_local.json) - the estate's own palms
  5. write model_card.json (status: candidate). Activation is a separate, human decision in the app.

Usage: python -I ml/feature1/retrain_pipeline.py --base C:/AgriNexaData/datasets/d1_flower_v1 --local <dir>
         --runs C:/AgriNexaData/runs/feature1 --run-name <name> --videos <D1 videos> --names reports/phase1/d1_videos.json
"""
import argparse, json, logging, os, shutil, subprocess, sys, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("retrain")
DEFAULT_RECIPE = {"classes": "flower", "aug": "basic", "epochs": 8, "lr": 0.005, "batch": 4}


def link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def merge(base, local, out):
    counts = {}
    for sp in ("train", "val", "test"):
        for sub in ("images", "labels"):
            os.makedirs(os.path.join(out, sub, sp), exist_ok=True)
        n = 0
        sources = [(base, "")] + ([(local, "local_")] if sp != "test" else [])
        for root, prefix in sources:
            idir = os.path.join(root, "images", sp)
            if not os.path.isdir(idir):
                continue
            for f in os.listdir(idir):
                link_or_copy(os.path.join(idir, f), os.path.join(out, "images", sp, prefix + f))
                link_or_copy(os.path.join(root, "labels", sp, f[:-4] + ".txt"), os.path.join(out, "labels", sp, prefix + f[:-4] + ".txt"))
                n += 1
        counts[sp] = n
    card = json.load(open(os.path.join(base, "dataset_card.json"), encoding="utf-8"))
    card.update(dataset=f"{card['dataset']} + local expert-verified data ({os.path.basename(local)})",
                created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), merged_counts=counts,
                local_source=os.path.abspath(local), note="test split = base test only (kept fixed for comparability)")
    json.dump(card, open(os.path.join(out, "dataset_card.json"), "w", encoding="utf-8"), indent=2)
    shutil.copy2(os.path.join(base, "manifest.csv"), os.path.join(out, "manifest.csv"))  # video mapping for base images
    return counts


def run(cmd, logf):
    log.info("running: %s", " ".join(cmd))
    with open(logf, "a", encoding="utf-8") as f:
        r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode:
        raise SystemExit(f"step failed ({r.returncode}): {' '.join(cmd[:4])} - see {logf}")


def eval_local(run_dir, local):
    """Box / image metrics on the local held-out test split, threshold taken from eval_test.json (chosen on val)."""
    sys.path.insert(0, HERE)
    import torch
    from metrics import average_precision, image_presence, pr_at_threshold
    from train import FlowerDataset, collate, flower_label, model_from_checkpoint, predict
    if not os.path.isdir(os.path.join(local, "images", "test")) or not os.listdir(os.path.join(local, "images", "test")):
        return {"available": False, "reason": "no local held-out images"}
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    st = torch.load(os.path.join(run_dir, "best.pt"), map_location="cpu", weights_only=False)
    thr = json.load(open(os.path.join(run_dir, "eval_test.json")))["threshold_from_val"]
    m = model_from_checkpoint(st, dev)
    dl = torch.utils.data.DataLoader(FlowerDataset(local, "test", False), 4, collate_fn=collate)
    P, G = predict(m, dl, dev, flower_label(st["config"]))
    return {"available": True, "images": len(G), "flower_boxes": int(sum(len(g) for g in G.values())), "threshold": thr,
            "ap50": average_precision(P, G, 0.5), "box": pr_at_threshold(P, G, thr), "image": image_presence(P, G, thr)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--local", required=True)
    ap.add_argument("--runs", required=True); ap.add_argument("--run-name", required=True)
    ap.add_argument("--videos", required=True); ap.add_argument("--names", required=True)
    ap.add_argument("--recipe", default=None, help="JSON string, e.g. '{\"aug\":\"strong\",\"epochs\":8}'")
    ap.add_argument("--status-file", default=None)
    a = ap.parse_args()
    recipe = {**DEFAULT_RECIPE, **(json.loads(a.recipe) if a.recipe else {})}
    recipe["classes"] = "flower"  # local data has Flower boxes only - a 5-class model would learn wrong background
    run_dir = os.path.join(a.runs, a.run_name)
    work = os.path.join(os.path.dirname(a.base), f"merged_{a.run_name}")
    os.makedirs(os.path.dirname(run_dir), exist_ok=True)
    logf = os.path.join(os.path.dirname(run_dir), f"{a.run_name}.pipeline.log")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(logf, encoding="utf-8"), logging.StreamHandler()])

    def status(stage, **kw):
        log.info("stage: %s %s", stage, kw or "")
        if a.status_file:
            json.dump({"stage": stage, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **kw},
                      open(a.status_file, "w"), indent=1)

    t0 = time.time(); py = sys.executable
    status("merging"); counts = merge(a.base, a.local, work)
    status("training", merged=counts)
    run([py, "-I", "-X", "utf8", os.path.join(HERE, "train.py"), "--data", work, "--runs", a.runs, "--run-name", a.run_name,
         "--classes", recipe["classes"], "--aug", recipe["aug"], "--epochs", str(recipe["epochs"]), "--lr", str(recipe["lr"]),
         "--batch", str(recipe["batch"])], logf)
    status("evaluating")
    run([py, "-I", "-X", "utf8", os.path.join(HERE, "evaluate.py"), "--data", work, "--run", run_dir], logf)
    status("counting videos")
    run([py, "-I", "-X", "utf8", os.path.join(HERE, "count_videos.py"), "--data", work, "--run", run_dir,
         "--videos", a.videos, "--names", a.names], logf)
    status("local evaluation")
    loc = eval_local(run_dir, a.local)
    json.dump(loc, open(os.path.join(run_dir, "eval_local.json"), "w"), indent=2, default=float)
    ev = json.load(open(os.path.join(run_dir, "eval_test.json")))
    card = {"run": a.run_name, "status": "candidate", "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "recipe": recipe, "merged_counts": counts, "local_dataset": os.path.abspath(a.local),
            "test_base": {"ap50": ev["test"]["ap50"], "box_f1": ev["test"]["box"]["f1"], "image_f1": ev["test"]["image"]["f1"]},
            "test_local": loc, "minutes": round((time.time() - t0) / 60, 1)}
    json.dump(card, open(os.path.join(run_dir, "model_card.json"), "w"), indent=2, default=float)
    shutil.rmtree(work, ignore_errors=True)
    status("done", card=card)


if __name__ == "__main__":
    main()
