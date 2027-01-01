"""Conservative conflict checks on explicit, structured policy declarations."""

import json


class PolicyError(ValueError):
    """Invalid policy input."""


def _value(value):
    try:
        return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise PolicyError("Rule values must be JSON serializable") from exc


def check_policies(rules):
    """Report incompatible values or allow/deny decisions for overlapping scopes.

    Rules have id, scope, key, effect (set/allow/deny), and value.
    A global scope overlaps all exact scopes. This is not natural-language analysis.
    """
    if not isinstance(rules, list):
        raise PolicyError("Rules must be a list")
    seen = set()
    normalized = []
    for rule in rules:
        if not isinstance(rule, dict):
            raise PolicyError("Each rule must be an object")
        for field in ("id", "scope", "key", "effect"):
            if not isinstance(rule.get(field), str) or not rule[field].strip():
                raise PolicyError(f"Rule requires nonempty {field}")
        if rule["id"] in seen:
            raise PolicyError(f"Duplicate rule ID: {rule['id']}")
        seen.add(rule["id"])
        if rule["effect"] not in {"set", "allow", "deny"} or "value" not in rule:
            raise PolicyError("Effect must be set, allow, or deny, and value must exist")
        normalized.append((rule, _value(rule["value"])))
    conflicts = []
    for index, (left, lv) in enumerate(normalized):
        for right, rv in normalized[index + 1:]:
            overlap = left["scope"] == right["scope"] or "global" in {left["scope"], right["scope"]}
            if not overlap or left["key"] != right["key"]:
                continue
            effects = {left["effect"], right["effect"]}
            if effects == {"set"} and lv != rv:
                reason = "different_required_values"
            elif effects == {"allow", "deny"} and lv == rv:
                reason = "contradictory_permission"
            else:
                continue
            conflicts.append({"left": left["id"], "right": right["id"], "key": left["key"], "reason": reason,
                              "scopes": [left["scope"], right["scope"]]})
    return conflicts
