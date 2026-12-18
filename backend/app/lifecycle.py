"""Rule lifecycle: compile -> validate -> backtest -> approve/activate (versioned) -> hot-load into the live rule set."""
from __future__ import annotations
from app.pipeline.rules import compiler, validator
from app.pipeline.rules.backtest import backtest
from app.pipeline.rules.schema import Rule, normalize_spec
from app.seed import default_rules


class RuleManager:
    def __init__(self, store) -> None:
        self.store = store
        self.active: dict[str, Rule] = {}
        self.reload()

    def reload(self) -> None:
        self.active = {}
        latest: dict[str, dict] = {}
        for r in self.store.rules():          # ordered by rule_id, version desc
            latest.setdefault(r["rule_id"], r)
        for rid, row in latest.items():
            if row["status"] == "active":
                self.active[rid] = Rule(**normalize_spec({**row["spec"], "version": row["version"]}))
        if not self.active and not latest:
            for r in default_rules():
                self.active[r.id] = r

    def active_rules(self) -> list[Rule]:
        return list(self.active.values())

    def compile(self, text: str) -> dict:
        out = compiler.compile_rule(text)
        out["validation"] = validator.validate(out["spec"], self.active_rules())
        if out.get("problems"):                           # the keyword compiler did not understand the sentence: refuse, do not guess
            out["validation"] = {**out["validation"], "valid": False, "errors": list(out["validation"].get("errors", [])) + out["problems"]}
        return out

    def validate(self, spec: dict) -> dict:
        return validator.validate(spec, self.active_rules())

    def backtest(self, spec: dict) -> dict:
        v = self.validate(spec)
        if not v["valid"]:
            return {"error": v["errors"], "count": 0, "hits": []}
        return backtest(Rule(**v["rule"]), self.store)

    def activate(self, spec: dict, source_text: str = "") -> dict:
        v = self.validate(spec)
        if not v["valid"]:
            return {"ok": False, "errors": v["errors"]}
        rid = v["rule"]["id"]
        versions = [r["version"] for r in self.store.rules() if r["rule_id"] == rid]
        version = (max(versions) + 1) if versions else 1
        for r in self.store.rules():
            if r["rule_id"] == rid and r["status"] == "active":
                self.store.set_rule_status(rid, r["version"], "disabled")    # never overwrite: old version disabled
        spec = dict(v["rule"], version=version)
        bt = backtest(Rule(**spec), self.store)
        self.store.save_rule(rid, version, "active", spec, source_text, {"count": bt["count"]})
        self.active[rid] = Rule(**spec)                                       # hot-load
        return {"ok": True, "rule_id": rid, "version": version, "backtest_count": bt["count"]}

    def disable(self, rule_id: str) -> bool:
        found = False
        for r in self.store.rules():
            if r["rule_id"] == rule_id and r["status"] == "active":
                self.store.set_rule_status(rule_id, r["version"], "disabled"); found = True
        self.active.pop(rule_id, None)
        return found

    def listing(self) -> list[dict]:
        hits = self.store.alert_counts_by_rule()
        latest: dict[str, dict] = {}
        for r in self.store.rules():
            latest.setdefault(r["rule_id"], r)
        return [{"rule_id": rid, "version": r["version"], "status": r["status"], "spec": r["spec"], "source_text": r["source_text"],
                 "backtest": r["backtest"], "alerts": hits.get(rid, 0)} for rid, r in latest.items()]
