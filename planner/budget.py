"""Predicts trip cost, then adapts to what each user really spends.

There is no open dataset of itemised Indian trip costs, so the base model is
trained on SIMULATED trips from `simulate()`. Its scores show the pipeline
works; they do not show accuracy on real trips. Real data enters through
`learn_factors`, which corrects estimates using a user's logged spending.
"""
import json
from functools import lru_cache
from math import ceil, exp, log
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split

from .data import ORIGINS, destinations, haversine_km

CATEGORIES = ["stay", "food", "local_transport", "getting_there"]
ALL_CATEGORIES = CATEGORIES + ["activities"]
LABELS = {"stay": "Stay", "food": "Food", "local_transport": "Local transport",
          "getting_there": "Getting there", "activities": "Entry and activities"}
STYLES = {"budget": 0, "comfort": 1, "premium": 2}
MODEL_FILE = Path(__file__).resolve().parent.parent / "instance" / f"budget-{sklearn.__version__}.joblib"

ROOM = [900, 2600, 7000]      # per room per night
MEALS = [450, 950, 2200]      # per person per day
RIDES = [350, 900, 2200]      # per day, per vehicle of four


def features(destination_id, origin, days, travellers, style, month):
    d = destinations()[destination_id]
    km = haversine_km(ORIGINS[origin], (d["lat"], d["lon"]))
    return [d["cost_level"], km, days, travellers, STYLES[style], int(month in d["peak_months"])]


def simulate(n=6000, seed=7):
    """Rule-based trip costs with random variation, in rupees."""
    rng = np.random.default_rng(seed)
    ids, origins = list(destinations()), list(ORIGINS)
    X, Y = [], []
    for _ in range(n):
        style = int(rng.integers(3))
        days, people = int(rng.integers(1, 7)), int(rng.integers(1, 9))
        x = features(ids[rng.integers(len(ids))], origins[rng.integers(len(origins))], days, people,
                     list(STYLES)[style], int(rng.integers(1, 13)))
        level, km, peak = x[0], x[1], x[5]
        nights = max(days - 1, 0)
        stay = ROOM[style] * level * (1.35 if peak else 1) * ceil(people / 2) * nights
        food = MEALS[style] * level ** 0.6 * people * days
        local = RIDES[style] * level * ceil(people / 4) * days
        per_km = [0.9, 2.0, 5.5][style]
        there = 2 * people * (150 + km * 1.25 * per_km) * (1.15 if peak else 1)
        noise = np.exp(rng.normal(0, [0.22, 0.18, 0.25, 0.2]))
        X.append(x)
        Y.append(np.array([stay, food, local, there]) * noise)
    return np.array(X), np.array(Y)


def train():
    X, Y = simulate()
    Xtr, Xte, Ytr, Yte = train_test_split(X, Y, test_size=0.25, random_state=0)
    models = [GradientBoostingRegressor(n_estimators=250, max_depth=4, learning_rate=0.08,
                                        random_state=0).fit(Xtr, np.log1p(Ytr[:, i]))
              for i in range(len(CATEGORIES))]
    pred = np.column_stack([np.expm1(m.predict(Xte)) for m in models])
    total, actual = pred.sum(1), Yte.sum(1)
    # Baseline: average cost per person per day for the travel style.
    rate = {s: (Ytr[Xtr[:, 4] == s].sum(1) / (Xtr[Xtr[:, 4] == s][:, 2] * Xtr[Xtr[:, 4] == s][:, 3])).mean()
            for s in range(3)}
    base = np.array([rate[int(x[4])] * x[2] * x[3] for x in Xte])
    ratio = actual / total
    metrics = {
        "data": "simulated",
        "train_rows": len(Xtr), "test_rows": len(Xte),
        "model_mae_inr": round(mean_absolute_error(actual, total)),
        "baseline_mae_inr": round(mean_absolute_error(actual, base)),
        "model_mape_pct": round(float(np.mean(abs(actual - total) / actual)) * 100, 1),
        "baseline_mape_pct": round(float(np.mean(abs(actual - base) / actual)) * 100, 1),
        "range_80pct": [round(float(q), 3) for q in np.quantile(ratio, [0.1, 0.9])],
    }
    return {"models": models, "metrics": metrics}


@lru_cache
def bundle():
    if MODEL_FILE.exists():
        return joblib.load(MODEL_FILE)
    b = train()
    MODEL_FILE.parent.mkdir(exist_ok=True)
    joblib.dump(b, MODEL_FILE)
    return b


def predict_base(destination_id, origin, days, travellers, style, month):
    x = np.array([features(destination_id, origin, days, travellers, style, month)])
    out = {c: max(0, float(np.expm1(m.predict(x)[0]))) for c, m in zip(CATEGORIES, bundle()["models"])}
    if days == 1:
        out["stay"] = 0.0
    return out


def learn_factors(history, strength=1.0):
    """history: [(base_estimate, actual)] per trip. Returns a multiplier per category.

    Works on log ratios and shrinks towards 1, so one odd trip cannot swing the
    estimate; the more trips are logged, the more the user's own data counts.
    """
    factors = {}
    for c in ALL_CATEGORIES:
        logs = [log(min(max(a[c] / b[c], 0.2), 5)) for b, a in history
                if b.get(c, 0) > 0 and a.get(c, 0) > 0]
        factors[c] = round(exp(sum(logs) / (len(logs) + strength)), 3) if logs else 1.0
    return factors


def estimate(base, factors):
    parts = {c: int(round(base.get(c, 0) * factors.get(c, 1.0), -1)) for c in ALL_CATEGORIES}
    total = sum(parts.values())
    lo, hi = bundle()["metrics"]["range_80pct"]
    return {"parts": parts, "total": total,
            "low": int(round(total * lo, -2)), "high": int(round(total * hi, -2))}


def adaptation_test(users=400, trips=6, seed=3):
    """Simulated users with their own spending habits: does logging trips cut the error?"""
    rng = np.random.default_rng(seed)
    errors = np.zeros((users, trips))
    for u in range(users):
        habit = np.exp(rng.normal(0, 0.3, len(ALL_CATEGORIES)))
        history = []
        for t in range(trips):
            base = dict(zip(ALL_CATEGORIES, rng.uniform(1500, 15000, len(ALL_CATEGORIES))))
            actual = {c: base[c] * h * float(np.exp(rng.normal(0, 0.15)))
                      for c, h in zip(ALL_CATEGORIES, habit)}
            f = learn_factors(history)
            guess = sum(base[c] * f[c] for c in ALL_CATEGORIES)
            errors[u, t] = abs(guess - sum(actual.values())) / sum(actual.values())
            history.append((base, actual))
    return [round(float(e) * 100, 1) for e in errors.mean(0)]


def write_report(path):
    report = dict(bundle()["metrics"], adaptation_error_pct_by_trips_logged=adaptation_test())
    Path(path).write_text(json.dumps(report, indent=2) + "\n")
    return report
