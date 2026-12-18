"""rules_by_hour[hour][(object_type, zone)] -> rules.  O(k) lookup, independent of total rule count."""
from __future__ import annotations
from collections import defaultdict
from app.pipeline.rules.schema import Rule


class RuleIndex:
    def __init__(self) -> None:
        self.by_hour: dict[int, dict[tuple[str, str], list[Rule]]] = {h: defaultdict(list) for h in range(24)}
        self.rules: dict[str, Rule] = {}

    def add(self, rule: Rule) -> None:
        self.remove(rule.id)
        self.rules[rule.id] = rule
        for h in rule.hours():
            for z in rule.zones():
                self.by_hour[h][(rule.on.object_type, z)].append(rule)

    def remove(self, rule_id: str) -> None:
        if rule_id not in self.rules:
            return
        del self.rules[rule_id]
        for h in range(24):
            for key, lst in list(self.by_hour[h].items()):
                self.by_hour[h][key] = [r for r in lst if r.id != rule_id]

    def candidates(self, hour: int, object_type: str, zone: str) -> list[Rule]:
        b = self.by_hour[hour]
        seen, out = set(), []
        for key in ((object_type, zone), (object_type, "*"), ("*", zone), ("*", "*")):
            for r in b.get(key, ()):
                if r.id not in seen:
                    seen.add(r.id)
                    out.append(r)
        return out

    def __len__(self) -> int:
        return len(self.rules)
