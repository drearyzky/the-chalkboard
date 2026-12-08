"""Measure CA weights per position from a save's players, so the app ships its own numbers.

Usage:
    fmsave export SAVE players --all --format json > players.json
    python tools/measure_ca_weights.py players.json -o src/backroom/data/fm27_ca_weights.json
    python tools/measure_ca_weights.py --self-test

Needs numpy and scipy (`pip install numpy scipy`): dev-only, not a project dependency.

Method: for each position group, take players whose natural (rating 20) positions all fall in that one group, so
their CA belongs to it; left-sided players are mirrored (feet swapped). Fit CA ~ a + sum(w * raw attribute) with
w >= 0, then scale each position's weights to sum to 100.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
from scipy.optimize import lsq_linear

GROUPS = {"GK": ["gk"], "DR": ["dr", "dl"], "DC": ["dc"], "WBR": ["wbr", "wbl"], "DM": ["dm"], "MR": ["mr", "ml"],
          "MC": ["mc"], "AMR": ["amr", "aml"], "AMC": ["amc"], "ST": ["stc"]}
GROUP_OF = {k: g for g, ks in GROUPS.items() for k in ks}
LEFT = {"dl", "wbl", "ml", "aml"}


def attribute_keys(players: list[dict]) -> list[str]:
    for p in players:
        if p.get("raw_attributes"):
            return sorted(p["raw_attributes"]) + ["left_foot", "right_foot"]
    raise SystemExit("no player has raw_attributes")


def samples(players: list[dict], keys: list[str]) -> dict[str, tuple[list, list]]:
    out = {g: ([], []) for g in GROUPS}
    for p in players:
        ca, pos = (p.get("ability") or {}).get("current"), p.get("positions") or {}
        natural = [k for k, v in pos.items() if v == 20 and k in GROUP_OF]
        groups = {GROUP_OF[k] for k in natural}
        if not ca or not p.get("raw_attributes") or len(groups) != 1:
            continue
        a = dict(p["raw_attributes"])
        lf, rf = p.get("raw_left_foot"), p.get("raw_right_foot")
        a["left_foot"], a["right_foot"] = (rf, lf) if all(k in LEFT for k in natural) else (lf, rf)
        row = [a.get(k) for k in keys]
        if None not in row:
            g = groups.pop()
            out[g][0].append(row)
            out[g][1].append(ca)
    return out


def fit(X, y) -> tuple[np.ndarray, float]:
    """Weights (w >= 0, intercept free) and R^2."""
    X, y = np.asarray(X, float), np.asarray(y, float)
    A = np.hstack([X, np.ones((len(X), 1))])
    n = X.shape[1]
    res = lsq_linear(A, y, bounds=([0.0] * n + [-np.inf], [np.inf] * (n + 1)))
    pred = A @ res.x
    return res.x[:-1], float(1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum())


def measure(players: list[dict]) -> dict[str, dict[str, float]]:
    keys = attribute_keys(players)
    weights = {}
    for g, (X, y) in samples(players, keys).items():
        if len(y) < 2 * len(keys):
            raise SystemExit(f"{g}: only {len(y)} players, too few to measure")
        w, r2 = fit(X, y)
        print(f"{g:4} n={len(y):5}  R2={r2:.3f}")
        weights[g] = {k: round(float(v * 100 / w.sum()), 2) for k, v in zip(keys, w)}
    return dict(sorted(weights.items()))


def self_test() -> None:
    rng = np.random.default_rng(1)
    true = rng.uniform(0, 3, 10)
    true[[2, 7]] = 0
    X = rng.integers(1, 101, (500, 10))
    y = 5 + X @ true + rng.normal(0, 0.5, 500)
    w, r2 = fit(X, y)
    assert np.abs(w - true).max() < 0.5 and r2 > 0.99, (w, true, r2)
    print("self-test ok")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("players", nargs="?")
    ap.add_argument("-o", "--out")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not (a.players and a.out):
        ap.error("players.json and -o are needed")
    with open(a.players, encoding="utf-8") as f:
        weights = measure(json.load(f))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(weights, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    main()
