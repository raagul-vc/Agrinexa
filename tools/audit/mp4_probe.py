"""AgriNexa Phase 1 - read-only MP4 metadata probe (pure Python, no decoder needed).

Reads the MP4 box structure to get duration, video track size, frame count and fps for each video,
and decodes the Indonesian bunch-count words in the file names (e.g. 'Mentah 5 kurang masak 1').

Usage:  python -I tools/audit/mp4_probe.py --root <.../videos> --out reports/phase1
"""
import argparse, json, logging, os, re, struct
from collections import Counter

log = logging.getLogger("mp4_probe")
CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
# Indonesian words used in file names -> class (to be verified visually, see report)
TERMS = {"mentah": "Unripe", "kurang masak": "Underripe", "terlalu masak": "Overripe", "masak": "Ripe", "matang": "Ripe",
         "bunga": "Flower", "abnormal": "Abnormal"}


def boxes(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        size, typ = struct.unpack(">I4s", hdr)
        hl = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]; hl = 16
        elif size == 0:
            size = end - pos
        if size < hl:
            return
        yield typ, pos + hl, pos + size
        pos += size


def probe(path):
    info = {"tracks": []}
    with open(path, "rb") as f:
        end = os.path.getsize(path)

        def walk(s, e, trk):
            for typ, bs, be in boxes(f, s, e):
                if typ == b"mvhd":
                    f.seek(bs); v = f.read(1)[0]; f.seek(bs + (20 if v == 1 else 12))
                    ts, dur = struct.unpack(">IQ" if v == 1 else ">II", f.read(12 if v == 1 else 8))
                    info["duration_s"] = round(dur / ts, 3) if ts else None
                elif typ == b"tkhd":
                    f.seek(be - 8); w, h = struct.unpack(">II", f.read(8)); trk["w"], trk["h"] = w >> 16, h >> 16
                    f.seek(be - 44); trk["matrix_a"], trk["matrix_b"] = struct.unpack(">ii", f.read(8))
                elif typ == b"mdhd":
                    f.seek(bs); v = f.read(1)[0]; f.seek(bs + (20 if v == 1 else 12))
                    ts, dur = struct.unpack(">IQ" if v == 1 else ">II", f.read(12 if v == 1 else 8))
                    trk["timescale"], trk["dur"] = ts, dur
                elif typ == b"hdlr":
                    f.seek(bs + 8); trk["handler"] = f.read(4).decode("latin1")
                elif typ == b"stsd":
                    f.seek(bs + 12); trk["codec"] = f.read(4).decode("latin1")
                elif typ == b"stsz":
                    f.seek(bs + 4); ss, cnt = struct.unpack(">II", f.read(8)); trk["samples"] = cnt
                elif typ == b"trak":
                    t = {}; walk(bs, be, t); info["tracks"].append(t)
                elif typ in CONTAINERS:
                    walk(bs, be, trk)
        walk(0, end, info)
    v = next((t for t in info["tracks"] if t.get("handler") == "vide"), None)
    out = {"duration_s": info.get("duration_s")}
    if v:
        rot = {(0, 65536): 0, (0, -65536): 90}.get((v.get("matrix_a"), v.get("matrix_b")), "other")
        out.update(w=v.get("w"), h=v.get("h"), codec=v.get("codec"), frames=v.get("samples"),
                   fps=round(v["samples"] / (v["dur"] / v["timescale"]), 2) if v.get("dur") else None,
                   rotation_matrix=rot)
    out["has_audio"] = any(t.get("handler") == "soun" for t in info["tracks"])
    return out


def name_counts(name):
    n = name.lower()
    res = {}
    for term in sorted(TERMS, key=len, reverse=True):  # 'kurang masak' before 'masak'
        for m in re.finditer(re.escape(term) + r"\s*(\d+)", n):
            res[TERMS[term]] = res.get(TERMS[term], 0) + int(m.group(1))
        n = re.sub(re.escape(term) + r"\s*\d*", " ", n)
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rows = []
    for dp, _, fn in os.walk(a.root):
        for f in sorted(fn):
            if f.lower().endswith(".mp4"):
                p = os.path.join(dp, f)
                try:
                    r = probe(p); r["ok"] = True
                except Exception as e:
                    r = {"ok": False, "error": str(e)}; log.warning("probe failed %s: %s", f, e)
                r.update(file=os.path.relpath(p, a.root).replace("\\", "/"), bytes=os.path.getsize(p),
                         name_counts=name_counts(os.path.splitext(f)[0]))
                rows.append(r)
    ok = [r for r in rows if r["ok"] and r.get("duration_s")]
    durs = sorted(r["duration_s"] for r in ok)
    summ = {"videos": len(rows), "probe_failed": sum(1 for r in rows if not r["ok"]),
            "folders": dict(Counter(os.path.dirname(r["file"]) for r in rows)),
            "resolution": dict(Counter(f'{r.get("w")}x{r.get("h")} rot={r.get("rotation_matrix")}' for r in ok)),
            "codec": dict(Counter(r.get("codec") for r in ok)), "fps": dict(Counter(r.get("fps") for r in ok).most_common(8)),
            "duration_s": {"min": durs[0], "median": durs[len(durs) // 2], "max": durs[-1], "total_h": round(sum(durs) / 3600, 2)},
            "total_frames": sum(r.get("frames") or 0 for r in ok),
            "names_with_counts": sum(1 for r in rows if r["name_counts"]),
            "names_mentioning_flower": sum(1 for r in rows if "Flower" in r["name_counts"]),
            "flower_count_in_names_distribution": dict(Counter(r["name_counts"].get("Flower") for r in rows if "Flower" in r["name_counts"])),
            "name_examples_unparsed": [r["file"] for r in rows if not r["name_counts"]][:15]}
    with open(os.path.join(a.out, "d1_videos.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summ, "videos": rows}, f, indent=1, ensure_ascii=False)
    print(json.dumps(summ, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
