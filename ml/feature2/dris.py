"""DRIS (Diagnosis and Recommendation Integrated System) nutrient scoring for mature oil palm.

Uses the 10 pairwise nutrient ratio norms from Palm_AI's DRIS_Nutrient_Reference_3700 table
while correcting a column-alignment shift discovered in the original spreadsheet's `Value_*`
columns (audited in Module 2 Phase 1). Pairwise indices follow Beaufils (1973) symmetric form:
    f(X/Y) = ((X/Y) / norm - 1) * 100   if (X/Y) >= norm
           = (1 - norm / (X/Y)) * 100   if (X/Y) < norm
Index(A) = mean of signed f(...) over all 4 pairs containing A, so Sum(Index) == 0.
"""
from __future__ import annotations

DRIS_NORMS: dict[tuple[str, str], float] = {
    ("N", "P"): 16.98,
    ("N", "K"): 2.76,
    ("N", "Ca"): 4.21,
    ("N", "Mg"): 11.28,
    ("K", "P"): 6.84,
    ("K", "Ca"): 1.75,
    ("K", "Mg"): 4.57,
    ("Ca", "P"): 4.53,
    ("Mg", "P"): 1.81,
    ("Ca", "Mg"): 2.99,
}

# Mature oil palm frond #17 foliar reference ranges (% dry matter, B in ppm)
LEAF_OPT_RANGES: dict[str, tuple[float, float]] = {
    "N": (2.40, 2.80),
    "P": (0.15, 0.18),
    "K": (0.90, 1.25),
    "Ca": (0.50, 0.75),
    "Mg": (0.24, 0.35),
    "B_ppm": (15.0, 25.0),
}


def _pair_fn(ratio: float, norm: float) -> float:
    if ratio >= norm:
        return ((ratio / norm) - 1.0) * 100.0
    return (1.0 - (norm / max(ratio, 1e-9))) * 100.0


def score_leaf_sample(n_pct: float, p_pct: float, k_pct: float, ca_pct: float, mg_pct: float,
                      b_ppm: float | None = None) -> dict:
    """Compute symmetric Beaufils DRIS indices, Nutrient Balance Index (NBI), and statuses."""
    vals = {"N": float(n_pct), "P": float(p_pct), "K": float(k_pct), "Ca": float(ca_pct), "Mg": float(mg_pct)}
    for k, v in vals.items():
        if v <= 0:
            raise ValueError(f"{k} concentration must be positive, got {v}")

    sums = {k: 0.0 for k in vals}
    counts = {k: 0 for k in vals}
    pair_values: dict[str, float] = {}
    for (num, den), norm in DRIS_NORMS.items():
        ratio = vals[num] / vals[den]
        f = _pair_fn(ratio, norm)
        pair_values[f"{num}/{den}"] = round(f, 2)
        sums[num] += f
        sums[den] -= f
        counts[num] += 1
        counts[den] += 1

    indices = {k: round(sums[k] / counts[k], 2) for k in vals}
    nbi = round(sum(abs(v) for v in indices.values()), 2)
    limiting = min(indices, key=indices.get)
    excess = max(indices, key=indices.get)

    statuses: dict[str, str] = {}
    for k, (lo, hi) in LEAF_OPT_RANGES.items():
        v = b_ppm if k == "B_ppm" else vals.get(k)
        if v is None:
            statuses[k] = "missing"
        elif v < lo:
            statuses[k] = "low"
        elif v > hi:
            statuses[k] = "high"
        else:
            statuses[k] = "optimal"

    return {
        "indices": indices,
        "nbi": nbi,
        "most_limiting": limiting,
        "highest_excess": excess,
        "statuses": statuses,
        "pair_scores": pair_values,
    }
