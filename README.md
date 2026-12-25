# AI-Based Smart Travel Management System

A web app that builds a personalised, day-by-day travel plan for ten Indian destinations from your interests, budget and trip length. It then learns from what you really spend.

![Three-day Jaipur itinerary with costs](docs/trip.png)

## What it does

- **Itinerary generation:** picks places you are likely to enjoy, groups nearby ones into the same day, and gives each a time slot. Swap any stop you don't like.
- **Traveller personality matching:** a six-question quiz gives you a travel type and ranks destinations by how well they fit.
- **Adaptive budget prediction:** estimates stay, food, transport and activities, tells you if you are over budget, and suggests cheaper options. Log your real spending and later estimates adjust to your habits.
- **Dashboard with login:** saved trips, planned against spent, and a live "What would it cost?" calculator.

![Dashboard](docs/dashboard.png)

## How the AI parts work

```mermaid
flowchart LR
  Q[Quiz answers] --> T[Trait vector]
  T --> M[Cosine similarity<br>travel type and destinations]
  T --> R[Recommender<br>scores places]
  B[Budget model<br>gradient boosting] --> R
  R --> K[K-means<br>nearby places per day]
  K --> S[Scheduler<br>times and opening slots]
  S --> P[Itinerary]
  L[Logged spending] --> A[Learned correction<br>per category]
  A --> B
```

| Part | Method | Code |
|---|---|---|
| Personality | Six-trait vector, cosine similarity | `planner/personality.py` |
| Choosing places | Content-based scoring with a diversity penalty and a fee limit | `planner/itinerary.py` |
| Planning days | K-means on coordinates, then a rule-checked nearest-stop schedule | `planner/itinerary.py` |
| Budget | One gradient boosting model per cost category | `planner/budget.py` |
| Adapting | Average log ratio of spent to predicted, shrunk towards no change | `planner/budget.py` |

It runs without a GPU, API key or paid service.

## Results

Measured on **simulated** trips, because I found no open dataset of itemised Indian trip costs. They show that the method works, not how accurate it is on real trips.

| Test | Baseline | This project |
|---|---|---|
| Trip cost error (1,500 held-out trips) | 33.2% (average cost per person per day) | **10.1%** |
| Error for users with their own spending habits | 13.3% (nothing logged) | **7.6%** after 2 logged trips |

Reproduce with `python scripts/train_budget.py`. The full numbers are in `reports/budget_metrics.json`.

## Run it

Needs Python 3.10 or newer.

```bash
git clone https://github.com/Yashjaiswal01/smart-travel-planner.git
cd smart-travel-planner
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS or Linux
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The budget model trains itself the first time it is needed, which takes a few seconds.

Run the tests with `pip install -r requirements-dev.txt` and then `pytest`.

To host it, set the variables in `.env.example` and start it with `gunicorn "app:create_app()"`. SQLite needs a disk that survives restarts.

## Security

Passwords are hashed, every form has a CSRF token, SQL is parameterised, and each trip is only visible to its owner. There is no login rate limiting or email verification yet, so add those before a public launch.

## Limits

- Place details, coordinates and entry fees in `data/` are approximate and hand-compiled. Check them before travelling.
- Opening days, live prices, weather and bookings are not covered.
- Travel times are estimated from straight-line distance.

## Ideas for later

Real spending data from volunteers, more destinations, live weather, and plan descriptions written by an LLM.

## Built with

Python, Flask, scikit-learn, SQLite, HTML, CSS and JavaScript. Font: [Mukta](https://fonts.google.com/specimen/Mukta) (SIL Open Font License). Developed with help from Claude. MIT licensed.
