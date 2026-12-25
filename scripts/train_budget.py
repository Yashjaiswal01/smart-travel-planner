"""Retrain the budget model and refresh reports/budget_metrics.json."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from planner import budget  # noqa: E402

budget.MODEL_FILE.unlink(missing_ok=True)
print(budget.write_report(ROOT / "reports" / "budget_metrics.json"))
