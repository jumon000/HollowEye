import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from app.ingest.text_sim import parse_scenario_lines
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline
from app.seed import default_rules, seed
from app.store import Store


def frames(*lines, vid="t"):
    return parse_scenario_lines(list(lines), vid)


def run(*lines, rules=None, anomaly=None):
    """Run text-sim lines through the full online pipeline (no DB, no network)."""
    pipe = Pipeline(RuleEngine(rules if rules is not None else default_rules()), store=None, anomaly=anomaly, escalate_enabled=False)
    results = pipe.run(frames(*lines))
    return pipe, results


def alerts_of(results, rule_id=None):
    return [a for r in results for a in r.alerts if rule_id is None or a.rule_id == rule_id]


@pytest.fixture(scope="session")
def seeded():
    s = Store()
    seed(s)
    return s
