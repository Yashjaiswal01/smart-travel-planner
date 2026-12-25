import pytest

from planner import budget, itinerary, personality
from planner.data import TRAITS, destinations, places_for

FLAT = dict.fromkeys(TRAITS, 0.5)


def ids(plan):
    return [s["id"] for d in plan for s in d]


@pytest.mark.parametrize("dest", list(destinations()))
@pytest.mark.parametrize("pace", list(itinerary.PACE))
@pytest.mark.parametrize("days", [1, 3, 6])
@pytest.mark.parametrize("fees", [0, 800, 10000])
def test_plans_keep_every_rule(dest, pace, days, fees):
    plan = itinerary.build(dest, days, pace, FLAT, fees)
    assert len(plan) == days
    assert len(ids(plan)) == len(set(ids(plan))) > 0
    assert sum(s["fee_inr"] for d in plan for s in d) <= fees
    for day in plan:
        assert len(day) <= itinerary.PACE[pace]
        assert itinerary.fits(day)
        assert all(a["end"] <= b["start"] for a, b in zip(day, day[1:]))


def test_traits_change_the_plan():
    adventure = itinerary.build("manali", 2, "balanced", dict.fromkeys(TRAITS, 0.1) | {"adventure": 1}, 5000)
    culture = itinerary.build("manali", 2, "balanced", dict.fromkeys(TRAITS, 0.1) | {"culture": 1}, 5000)
    count = lambda plan, tag: sum(tag in s["tags"] for d in plan for s in d)
    assert count(adventure, "adventure") > count(culture, "adventure")
    assert count(culture, "culture") > count(adventure, "culture")


def test_swap_replaces_only_one_stop():
    plan = itinerary.build("mumbai", 2, "relaxed", FLAT, 5000)
    old = ids(plan)[0]
    new = itinerary.swap(plan, old, "mumbai", FLAT, 5000)
    assert old not in ids(new) and len(set(ids(plan)) & set(ids(new))) == len(ids(plan)) - 1
    everything = {p["id"] for p in places_for("mumbai")}
    assert itinerary.swap(plan, old, "mumbai", FLAT, 5000, avoid=everything) is None


def test_personality_types():
    assert personality.match_type(dict.fromkeys(TRAITS, 0.1) | {"adventure": 1, "nature": 0.6})["name"] == "Trailblazer"
    assert personality.match_type(dict.fromkeys(TRAITS, 0.1) | {"culture": 1})["name"] == "Story collector"
    with pytest.raises(ValueError):
        personality.score_quiz([0, 0])


def test_model_beats_baseline_and_moves_the_right_way():
    m = budget.bundle()["metrics"]
    assert m["model_mae_inr"] < m["baseline_mae_inr"] / 2

    def cost(**changes):
        trip = dict(destination_id="goa", origin="Delhi", days=3, travellers=2, style="budget", month=6)
        return sum(budget.predict_base(**(trip | changes)).values())

    assert cost(style="premium") > cost() and cost(days=6) > cost() and cost(travellers=6) > cost()


def test_budget_adapts_gradually():
    base = {"food": 1000}
    one = budget.learn_factors([(base, {"food": 1500})])["food"]
    many = budget.learn_factors([(base, {"food": 1500})] * 8)["food"]
    assert 1 < one < many < 1.5
    assert budget.learn_factors([])["food"] == 1
    assert budget.adaptation_test(users=100)[-1] < budget.adaptation_test(users=100)[0]
