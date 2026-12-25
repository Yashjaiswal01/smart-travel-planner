"""Smart Travel Planner: Flask routes."""
import json
import os
import secrets
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from planner import budget, db, itinerary, personality
from planner.data import ORIGINS, TRAITS, destinations

INSTANCE = Path(__file__).resolve().parent / "instance"
DUMMY_HASH = generate_password_hash("not-a-real-password")


def secret_key():
    """From the environment, or a random key saved in the untracked instance folder."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    f = INSTANCE / "secret_key"
    if not f.exists():
        f.write_text(secrets.token_hex(32))
        f.chmod(0o600)
    return f.read_text()


def create_app(config=None):
    INSTANCE.mkdir(exist_ok=True)
    app = Flask(__name__)
    app.config.update(SECRET_KEY=secret_key(), SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY") == "1",
                      MAX_CONTENT_LENGTH=64 * 1024,
                      DATABASE=os.environ.get("DATABASE", str(INSTANCE / "travel.db")))
    app.config.update(config or {})
    db.init_app(app)

    def csrf_token():
        return session.setdefault("csrf", secrets.token_hex(16))

    @app.before_request
    def before():
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
                abort(400, "This form has expired. Go back, reload the page and try again.")
        g.user = None
        if session.get("uid"):
            row = db.get_db().execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()
            if row:
                g.user = dict(row, traits=json.loads(row["traits"]) if row["traits"] else None)

    @app.context_processor
    def helpers():
        return dict(csrf_token=csrf_token, user=g.get("user"), labels=budget.LABELS,
                    destinations=destinations())

    @app.template_filter("inr")
    def inr(n):
        """Indian digit grouping: 1234567 -> 12,34,567"""
        s = str(abs(int(round(n))))
        head, tail = s[:-3], s[-3:]
        parts = []
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        return ("-" if n < 0 else "") + "₹" + ",".join(parts + [tail])

    @app.template_filter("day")
    def day(iso):
        d = date.fromisoformat(iso)
        return f"{d.day} {d:%b %Y}"

    @app.template_filter("clock")
    def clock(h):
        return f"{int(h):02d}:{int(round(h % 1 * 60)):02d}"

    def login_required(view):
        @wraps(view)
        def wrapped(*a, **k):
            if not g.user:
                flash("Log in to continue.")
                return redirect(url_for("login"))
            return view(*a, **k)
        return wrapped

    def sign_in(user_id):
        session.clear()
        session["uid"] = user_id

    def factors():
        history = [(t["base"], t["actual"]) for t in db.trips_of(g.user["id"]) if t["actual"]]
        return budget.learn_factors(history), len(history)

    def read_trip_form(src):
        """Validate trip inputs. Raises ValueError with a message for the user."""
        try:
            p = {"destination": src["destination"], "origin": src["origin"], "style": src["style"],
                 "pace": src.get("pace", "balanced"), "days": int(src["days"]),
                 "travellers": int(src["travellers"]), "budget": int(src.get("budget") or 0),
                 "start": date.fromisoformat(src["start"]).isoformat()}
        except (KeyError, ValueError):
            raise ValueError("Fill in every field, using whole numbers.") from None
        if p["destination"] not in destinations() or p["origin"] not in ORIGINS \
                or p["style"] not in budget.STYLES or p["pace"] not in itinerary.PACE:
            raise ValueError("Pick one of the listed options.")
        if not 1 <= p["days"] <= 6:
            raise ValueError("Trips can be 1 to 6 days long.")
        if not 1 <= p["travellers"] <= 8:
            raise ValueError("Plan for 1 to 8 travellers.")
        if not 0 <= p["budget"] <= 10_000_000:
            raise ValueError("Enter a budget between ₹0 and ₹1,00,00,000.")
        return p

    def base_for(p):
        return budget.predict_base(p["destination"], p["origin"], p["days"], p["travellers"],
                                   p["style"], int(p["start"][5:7]))

    def fees(plan, travellers):
        return sum(s["fee_inr"] for d in plan for s in d) * travellers

    def fee_budget(p, base, f):
        """Entry-fee money per person: what the budget leaves after fixed costs."""
        fixed = sum(budget.estimate(base, f)["parts"][c] for c in budget.CATEGORIES)
        left = (p["budget"] - fixed) / p["travellers"] / f["activities"]
        ceiling = [500, 1500, 4000][budget.STYLES[p["style"]]] * p["days"]
        # Always allow a little, so an over-budget trip still gets a usable plan to compare.
        return min(max(left, 150 * p["days"]), ceiling)

    @app.get("/")
    def index():
        return redirect(url_for("dashboard")) if g.user else render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()[:60]
            email = request.form.get("email", "").strip()[:200]
            password = request.form.get("password", "")
            if not name or "@" not in email:
                flash("Enter your name and a valid email address.")
            elif not 8 <= len(password) <= 200:
                flash("Use a password of at least 8 characters.")
            else:
                try:
                    cur = db.get_db().execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, generate_password_hash(password)))
                    db.get_db().commit()
                    sign_in(cur.lastrowid)
                    return redirect(url_for("quiz"))
                except sqlite3.IntegrityError:
                    flash("That email already has an account. Log in instead.")
        return render_template("auth.html", mode="register")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            row = db.get_db().execute("SELECT * FROM users WHERE email=?",
                                      (request.form.get("email", "").strip(),)).fetchone()
            # Hash even when the email is unknown, so timing does not reveal accounts.
            ok = check_password_hash(row["password_hash"] if row else DUMMY_HASH,
                                     request.form.get("password", ""))
            if row and ok:
                sign_in(row["id"])
                return redirect(url_for("dashboard"))
            flash("Email or password is wrong.")
        return render_template("auth.html", mode="login")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("index"))

    @app.route("/quiz", methods=["GET", "POST"])
    @login_required
    def quiz():
        if request.method == "POST":
            try:
                answers = [int(request.form[f"q{i}"]) for i in range(len(personality.QUIZ))]
                traits = personality.score_quiz(answers)
            except (KeyError, ValueError):
                flash("Answer all six questions to see your travel type.")
            else:
                db.get_db().execute("UPDATE users SET traits=? WHERE id=?",
                                    (json.dumps(traits), g.user["id"]))
                db.get_db().commit()
                return redirect(url_for("plan"))
        return render_template("quiz.html", quiz=personality.QUIZ)

    @app.route("/plan", methods=["GET", "POST"])
    @login_required
    def plan():
        if not g.user["traits"]:
            return redirect(url_for("quiz"))
        if request.method == "POST":
            try:
                p = read_trip_form(request.form)
            except ValueError as e:
                flash(str(e))
            else:
                p["interests"] = [t for t in request.form.getlist("interests") if t in TRAITS]
                p["traits"] = personality.blend(g.user["traits"], p["interests"])
                f, _ = factors()
                base = base_for(p)
                p["fee_budget"] = fee_budget(p, base, f)
                days = itinerary.build(p["destination"], p["days"], p["pace"], p["traits"], p["fee_budget"])
                base["activities"] = fees(days, p["travellers"])
                cur = db.get_db().execute(
                    "INSERT INTO trips (user_id, destination, params, plan, base, estimate) VALUES (?,?,?,?,?,?)",
                    (g.user["id"], p["destination"], json.dumps(p), json.dumps(days), json.dumps(base),
                     json.dumps(budget.estimate(base, f))))
                db.get_db().commit()
                return redirect(url_for("trip", trip_id=cur.lastrowid))
        ranked = personality.rank_destinations(g.user["traits"])
        return render_template("plan.html", ranked=ranked, kind=personality.match_type(g.user["traits"]),
                               origins=ORIGINS, styles=budget.STYLES, paces=itinerary.PACE, traits=TRAITS,
                               form=request.form, today=date.today().isoformat())

    def own_trip(trip_id):
        return db.trip_of(trip_id, g.user["id"]) or abort(404)

    def cheaper_options(t):
        """What would bring an over-budget trip back inside the budget."""
        p, out = t["params"], []
        f, _ = factors()
        styles = list(budget.STYLES)
        tries = [(dict(p, style=s), f"Travel in {s} style") for s in reversed(styles[:styles.index(p["style"])])]
        tries += [(dict(p, days=d), f"Stay {d} day{'s' if d > 1 else ''}") for d in range(p["days"] - 1, 0, -1)]
        for q, text in tries:
            total = budget.estimate(base_for(q), f)["total"]
            if total <= p["budget"]:
                out.append({"text": text, "total": total})
        return out[:3]

    @app.get("/trips/<int:trip_id>")
    @login_required
    def trip(trip_id):
        t = own_trip(trip_id)
        over = t["estimate"]["total"] - t["params"]["budget"]
        return render_template("trip.html", t=t, d=destinations()[t["destination"]], over=over,
                               options=cheaper_options(t) if over > 0 else [],
                               categories=budget.ALL_CATEGORIES)

    @app.post("/trips/<int:trip_id>/swap/<int:place_id>")
    @login_required
    def swap(trip_id, place_id):
        t = own_trip(trip_id)
        p = t["params"]
        new = itinerary.swap(t["plan"], place_id, t["destination"], p["traits"], p["fee_budget"], t["rejected"])
        if new is None:
            flash("No other place fits that day and your budget, so the stop stays.")
        else:
            base = dict(t["base"], activities=fees(new, p["travellers"]))
            db.update_trip(trip_id, g.user["id"], plan=new, base=base, rejected=t["rejected"] + [place_id],
                           estimate=budget.estimate(base, factors()[0]))
        return redirect(url_for("trip", trip_id=trip_id))

    @app.post("/trips/<int:trip_id>/spending")
    @login_required
    def spending(trip_id):
        own_trip(trip_id)
        try:
            actual = {c: int(request.form.get(c) or 0) for c in budget.ALL_CATEGORIES}
            if min(actual.values()) < 0 or max(actual.values()) > 10_000_000 or not any(actual.values()):
                raise ValueError
        except ValueError:
            flash("Enter what you spent in whole rupees, in at least one row.")
            return redirect(url_for("trip", trip_id=trip_id) + "#spending")
        db.update_trip(trip_id, g.user["id"], actual=actual)
        flash("Spending saved. Your next estimates will use it.")
        return redirect(url_for("dashboard"))

    @app.post("/trips/<int:trip_id>/delete")
    @login_required
    def delete(trip_id):
        own_trip(trip_id)
        db.get_db().execute("DELETE FROM trips WHERE id=? AND user_id=?", (trip_id, g.user["id"]))
        db.get_db().commit()
        flash("Trip deleted.")
        return redirect(url_for("dashboard"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        if not g.user["traits"]:
            return redirect(url_for("quiz"))
        trips = db.trips_of(g.user["id"])
        f, logged = factors()
        done = [t for t in trips if t["actual"]]
        compare = {c: {"planned": sum(t["estimate"]["parts"][c] for t in done),
                       "spent": sum(t["actual"][c] for t in done)} for c in budget.ALL_CATEGORIES}
        return render_template("dashboard.html", trips=trips, factors=f, logged=logged, compare=compare,
                               scale=max([v for c in compare.values() for v in c.values()] + [1]),
                               kind=personality.match_type(g.user["traits"]), traits=g.user["traits"],
                               top=personality.rank_destinations(g.user["traits"])[:3],
                               origins=ORIGINS, styles=budget.STYLES, today=date.today().isoformat())

    @app.get("/api/estimate")
    @login_required
    def api_estimate():
        try:
            p = read_trip_form(request.args)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        est = budget.estimate(base_for(p), factors()[0])
        est["parts"].pop("activities")
        return jsonify(est)

    @app.errorhandler(400)
    @app.errorhandler(404)
    def problem(e):
        text = e.description if e.code == 400 else "That page or trip does not exist, or it belongs to another account."
        return render_template("error.html", text=text), e.code

    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
