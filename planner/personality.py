"""Turns quiz answers into a trait vector, then matches it to traveller types and places."""
import numpy as np

from .data import TRAITS, destinations, places_for, tag_vector

# Each option adds weight to one or two traits.
QUIZ = [
    ("It is 7 am on day one. What are you doing?", [
        ("Already on a trail", {"adventure": 2, "nature": 1}),
        ("Beating the queue at a fort", {"culture": 2}),
        ("Finding the best breakfast stall", {"food": 2}),
        ("Sleeping in", {"relax": 2})]),
    ("Which photo do you take home?", [
        ("A mountain at sunrise", {"nature": 2}),
        ("Carved stone, close up", {"culture": 2}),
        ("Me mid-jump", {"adventure": 2}),
        ("A crowded market lane", {"shopping": 2, "food": 1})]),
    ("You have a free afternoon.", [
        ("Museum or heritage walk", {"culture": 2}),
        ("Cafe with a view", {"relax": 2, "food": 1}),
        ("Bazaar, with a list", {"shopping": 2}),
        ("Forest, lake or beach", {"nature": 2, "relax": 1})]),
    ("What is worth overspending on?", [
        ("A rafting or diving session", {"adventure": 2}),
        ("One unforgettable meal", {"food": 2}),
        ("Handmade textiles or crafts", {"shopping": 2, "culture": 1}),
        ("A massage", {"relax": 2})]),
    ("What would ruin a trip?", [
        ("Sitting still all day", {"adventure": 2}),
        ("Only seeing tourist shops", {"culture": 2}),
        ("Bland food", {"food": 2}),
        ("A minute-by-minute schedule", {"relax": 2})]),
    ("Pick a guide.", [
        ("A historian", {"culture": 2}),
        ("A birdwatcher", {"nature": 2}),
        ("A street-food vendor", {"food": 2, "shopping": 1}),
        ("A climbing instructor", {"adventure": 2, "nature": 1})]),
]

TYPES = {
    "Trailblazer": ("You plan around the thing that makes your heart race.",
                    {"adventure": 3, "nature": 2}),
    "Story collector": ("You want to know who built it and why.",
                        {"culture": 3, "food": 1}),
    "Flavour hunter": ("You navigate by smell and remember trips by meals.",
                       {"food": 3, "shopping": 1.5, "culture": 0.5}),
    "Slow wanderer": ("You would rather know one place well than tick off ten.",
                      {"relax": 3, "nature": 1.5}),
    "Bazaar explorer": ("You find a city through its markets.",
                        {"shopping": 3, "food": 1, "culture": 1}),
    "Nature seeker": ("You go where the phone signal gets weak.",
                      {"nature": 3, "relax": 1, "adventure": 1}),
}


def _vec(weights):
    return np.array([float(weights.get(t, 0)) for t in TRAITS])


def cosine(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(a @ b / d) if d else 0.0


def score_quiz(answers):
    """answers: one option index per question. Returns {trait: 0..1}."""
    if len(answers) != len(QUIZ):
        raise ValueError("Answer every question")
    total = np.zeros(len(TRAITS))
    for (_, options), a in zip(QUIZ, answers):
        if not 0 <= a < len(options):
            raise ValueError("Unknown answer")
        total += _vec(options[a][1])
    # A small floor keeps every kind of place possible, just less likely.
    total = total / total.max() * 0.9 + 0.1
    return dict(zip(TRAITS, total.round(3).tolist()))


def match_type(traits):
    v = _vec(traits)
    ranked = sorted(((cosine(v, _vec(w)), n) for n, (_, w) in TYPES.items()), reverse=True)
    score, name = ranked[0]
    return {"name": name, "text": TYPES[name][0], "score": round(score, 3),
            "runner_up": ranked[1][1]}


def rank_destinations(traits):
    v = _vec(traits)
    out = []
    for d in destinations().values():
        profile = np.sum([tag_vector(p["tags"]) for p in places_for(d["id"])], axis=0)
        out.append({"id": d["id"], "name": d["name"], "score": round(cosine(v, profile), 3)})
    return sorted(out, key=lambda r: -r["score"])


def blend(traits, interests):
    """Interests ticked for one trip count on top of the saved personality."""
    return {t: traits.get(t, 0.5) + (0.8 if t in interests else 0) for t in TRAITS}
