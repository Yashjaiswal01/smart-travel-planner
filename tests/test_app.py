import re


def test_full_journey(browser):
    assert "You are a" in browser.join().text
    r, tid = browser.plan()
    assert r.status_code == 200 and "Day 3" in r.text and "जयपुर" in r.text
    spend = dict(stay=9000, food=9000, local_transport=3000, getting_there=2500, activities=500)
    r = browser.post(f"/trips/{tid}/spending", spend)
    assert "Across 1 finished trip" in r.text and "% higher" in r.text


def test_logged_spending_changes_next_estimate(browser):
    browser.join()
    total = lambda r: int(re.search(r'class="total">₹([\d,]+)', r.text)[1].replace(",", ""))
    r, tid = browser.plan()
    before = total(r)
    browser.post(f"/trips/{tid}/spending", dict(stay=30000, food=30000, local_transport=9000, getting_there=9000))
    after = total(browser.plan(budget=100000)[0])
    assert after > before * 1.2


def test_over_budget_is_explained(browser):
    browser.join()
    r, _ = browser.plan(style="premium", days=5, budget=20000)
    assert "over your ₹20,000 budget" in r.text and "Travel in budget style" in r.text


def test_users_cannot_touch_each_others_trips(browser, other):
    browser.join()
    _, tid = browser.plan()
    other.join("b@example.com")
    assert other.get(f"/trips/{tid}").status_code == 404
    for action in ("delete", "spending", "swap/1"):
        assert other.post(f"/trips/{tid}/{action}", {"food": 1}).status_code == 404
    assert browser.get(f"/trips/{tid}").status_code == 200


def test_login_rules(browser):
    assert "Log in to continue" in browser.c.get("/dashboard", follow_redirects=True).text
    browser.join()
    browser.post("/logout")
    assert "is wrong" in browser.post("/login", {"email": "a@example.com", "password": "nope"}).text
    assert "Asha" in browser.post("/login", {"email": "A@example.com", "password": "correct-horse"}).text


def test_duplicate_email_and_short_password(browser):
    assert "at least 8" in browser.post("/register", {"name": "A", "email": "x@y.z", "password": "short"}).text
    browser.join()
    browser.post("/logout")
    assert "already has an account" in browser.post(
        "/register", {"name": "B", "email": "A@EXAMPLE.com", "password": "correct-horse"}).text


def test_post_without_csrf_is_refused(browser):
    assert browser.c.post("/login", data={"email": "a", "password": "b"}).status_code == 400


def test_bad_input(browser):
    browser.join()
    for bad in ({"days": 9}, {"days": "x"}, {"destination": "mars"}, {"travellers": 0}, {"start": "soon"}, {"budget": -5}):
        r, tid = browser.plan(**bad)
        assert tid is None and 'class="notice"' in r.text
    assert browser.get("/api/estimate?days=99").status_code == 400


def test_names_are_escaped(browser):
    browser.post("/register", {"name": "<script>alert(1)</script>", "email": "s@example.com", "password": "correct-horse"})
    browser.post("/quiz", {f"q{i}": 0 for i in range(6)})
    assert "<script>alert(1)" not in browser.get("/dashboard").text
