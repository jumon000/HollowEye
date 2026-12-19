from __future__ import annotations
from pydantic import ValidationError
from app.pipeline.rules.schema import Rule, normalize_spec
from app.zones import OBJECT_TYPES, ZONES, ACTIONS


def validate(spec: dict, existing: list[Rule] | None = None) -> dict:
    """-> {valid, errors[], warnings[], rule?}. Checks schema, vocabulary, and duplicates/overlaps."""
    errors: list[str] = []
    warnings: list[str] = []
    rule = None
    try:
        rule = Rule(**normalize_spec(spec))
    except ValidationError as e:
        errors += [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()]
    except TypeError as e:
        errors.append(str(e))
    if rule:
        if rule.on.object_type != "*" and rule.on.object_type not in OBJECT_TYPES:
            errors.append(f"unknown object_type {rule.on.object_type!r} (allowed: {', '.join(OBJECT_TYPES)})")
        for z in rule.zones():
            if z != "*" and z not in ZONES:
                errors.append(f"unknown zone {z!r} (allowed: {', '.join(ZONES)})")
        for c in rule.when:
            if c.field == "action" and c.op == "==" and c.value not in ACTIONS:
                errors.append(f"unknown action {c.value!r}")
        if rule.active:
            try:
                rule.hours()
            except Exception:
                errors.append("`active` must look like '22:00-05:00'")
        if rule.type == "absence" and not rule.expect_within_s:
            errors.append("absence rules need expect_within_s")
        if not errors:
            for other in existing or []:
                if other.id == rule.id:
                    continue
                same_bucket = (other.on.object_type == rule.on.object_type and set(other.zones()) & set(rule.zones())
                               and other.type == rule.type and other.on.subtype == rule.on.subtype)
                overlap = other.hours() & rule.hours()
                if same_bucket and overlap:
                    same_when = ([c.model_dump() for c in other.when] == [c.model_dump() for c in rule.when]
                                 and other.expect_within_s == rule.expect_within_s and other.active == rule.active)
                    (errors if same_when else warnings).append(
                        f"{'duplicate of' if same_when else 'overlaps with'} active rule '{other.id}' (same bucket and hours)")
    return {"valid": not errors, "errors": errors, "warnings": warnings, "rule": rule.model_dump(mode="json") if rule and not errors else None}
