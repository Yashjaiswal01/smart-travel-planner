"""Builds a day-by-day plan.

1. Score each place against the traveller's traits (content-based recommender).
2. Pick places greedily with a diversity penalty, inside the entry-fee budget.
3. Group them into days with k-means on coordinates, capped by pace.
4. Order each day by time of day and distance, then assign clock times.
5. Drop stops that do not fit in the day, and refill gaps with ones that do.
"""
import numpy as np
from sklearn.cluster import KMeans

from .data import TRAITS, haversine_km, places_for, tag_vector

PACE = {"relaxed": 2, "balanced": 3, "packed": 4}
DAY_START, LUNCH_FROM, EVENING_FROM = 9.0, 12.5, 17.0
SLOT = {"morning": 0, "any": 1, "evening": 2}
MAX_EVENING = 1
DIVERSITY = 0.35


def travel_hours(a, b):
    km = haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"])) * 1.4  # roads are not straight
    return km / 28 + 0.15, km


def affinity(place, traits):
    v = np.array([traits.get(t, 0) for t in TRAITS], float)
    return float(np.dot(v / (np.linalg.norm(v) or 1), tag_vector(place["tags"])))


def choose(places, traits, count, fee_budget, max_evening):
    chosen, spent = [], 0
    seen = np.zeros(len(TRAITS))
    pool = [(p, affinity(p, traits)) for p in places]
    while pool and len(chosen) < count:
        evenings = sum(p["best_time"] == "evening" for p in chosen)
        best = None
        for p, score in pool:
            if spent + p["fee_inr"] > fee_budget:
                continue
            if p["best_time"] == "evening" and evenings >= max_evening:
                continue
            overlap = float(np.dot(seen, tag_vector(p["tags"]))) / (len(chosen) or 1)
            value = score - DIVERSITY * overlap
            if best is None or value > best[0]:
                best = (value, p, score)
        if best is None:
            break
        _, p, score = best
        chosen.append(dict(p, match=round(score, 2)))
        seen += tag_vector(p["tags"])
        spent += p["fee_inr"]
        pool = [(q, s) for q, s in pool if q["id"] != p["id"]]
    return chosen


def group_into_days(places, days, per_day):
    if not places:
        return [[] for _ in range(days)]
    k = min(days, len(places))
    xy = np.array([[p["lat"], p["lon"] * np.cos(np.radians(p["lat"]))] for p in places])
    centres = KMeans(n_clusters=k, n_init=5, random_state=0).fit(xy).cluster_centers_
    while len(centres) < days:
        centres = np.vstack([centres, xy.mean(axis=0)])
    even = int(np.ceil(len(places) / days))
    cap = min(per_day, even)
    groups = [[] for _ in range(days)]
    dist = np.linalg.norm(xy[:, None] - centres[None], axis=2)
    # Evening-only places first, so no day gets two; then closest pairs.
    order = sorted(range(len(places)),
                   key=lambda i: (places[i]["best_time"] != "evening", dist[i].min()))
    for i in order:
        p = places[i]
        options = [d for d in range(days) if len(groups[d]) < cap]
        if p["best_time"] == "evening":
            free = [d for d in options
                    if sum(q["best_time"] == "evening" for q in groups[d]) < MAX_EVENING]
            options = free or options
        groups[min(options, key=lambda d: dist[i][d])].append(p)
    return groups


def schedule(day):
    """Order one day's places and give each a start and end time."""
    left, stops, clock, prev, had_lunch = list(day), [], DAY_START, None, False
    while left:
        slot = min(SLOT[p["best_time"]] for p in left)
        options = [p for p in left if SLOT[p["best_time"]] == slot]
        nxt = min(options, key=lambda p: travel_hours(prev, p)[0] if prev else p["lat"])
        left.remove(nxt)
        hours, km = travel_hours(prev, nxt) if prev else (0, 0)
        clock += hours
        if not had_lunch and clock >= LUNCH_FROM:
            clock, had_lunch = clock + 1, True
        if nxt["best_time"] == "evening":
            clock = max(clock, EVENING_FROM)
        clock = np.ceil(clock * 4) / 4
        stops.append(dict(nxt, start=float(clock), end=float(clock + nxt["hours"]),
                          km_from_previous=round(km, 1)))
        clock += nxt["hours"]
        prev = nxt
    return stops


def fits(stops):
    """Morning stops start by 12:30, daytime ones end by 19:00, evening ones by 22:00."""
    for s in stops:
        if s["best_time"] == "morning" and s["start"] > 12.5:
            return False
        if s["end"] > (22 if s["best_time"] == "evening" else 19):
            return False
    return True


def can_add(group, place):
    evenings = sum(p["best_time"] == "evening" for p in group + [place])
    return evenings <= MAX_EVENING and fits(schedule(group + [place]))


def build(destination_id, days, pace, traits, fee_budget):
    per_day = PACE[pace]
    pool = places_for(destination_id)
    chosen = choose(pool, traits, days * per_day, fee_budget, days * MAX_EVENING)

    result, homeless = [], []
    for group in group_into_days(chosen, days, per_day):
        kept = []
        for p in sorted(group, key=lambda p: -p["match"]):
            (kept if can_add(kept, p) else homeless).append(p)
        result.append(kept)

    ids = {p["id"] for g in result for p in g}
    spent = sum(p["fee_inr"] for g in result for p in g)
    spare = [dict(p, match=round(affinity(p, traits), 2)) for p in pool if p["id"] not in ids]
    waiting = sorted(spare, key=lambda p: (p["id"] not in {h["id"] for h in homeless}, -p["match"]))
    for p in waiting:
        if spent + p["fee_inr"] > fee_budget:
            continue
        for g in sorted(result, key=len):
            if len(g) < per_day and can_add(g, p):
                g.append(p)
                spent += p["fee_inr"]
                break
    return [schedule(g) for g in result]


def swap(plan, place_id, destination_id, traits, fee_budget, avoid=()):
    """Replace one stop with the best unused place. Returns None if nothing fits."""
    used = {s["id"] for day in plan for s in day} | set(avoid)
    fees = sum(s["fee_inr"] for day in plan for s in day if s["id"] != place_id)
    for i, day in enumerate(plan):
        if not any(s["id"] == place_id for s in day):
            continue
        rest = [s for s in day if s["id"] != place_id]
        pool = [p for p in places_for(destination_id)
                if p["id"] not in used and fees + p["fee_inr"] <= fee_budget and can_add(rest, p)]
        if not pool:
            return None
        best = max(pool, key=lambda p: affinity(p, traits))
        new = dict(best, match=round(affinity(best, traits), 2))
        return plan[:i] + [schedule(rest + [new])] + plan[i + 1:]
    return None
