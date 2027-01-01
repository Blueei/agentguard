"""Shared strict JSON encoding for comparisons and persisted evidence."""

import json


def encode_json(value):
    """Reject Python-only values and non-string object keys before encoding."""
    def validate(item, ancestors):
        if item is None or type(item) in (str, bool, int, float):
            return
        if not isinstance(item, (list, dict)):
            raise ValueError("Only JSON values are accepted")
        identity = id(item)
        if identity in ancestors:
            raise ValueError("Circular JSON value")
        ancestors.add(identity)
        try:
            if isinstance(item, dict):
                for key, child in item.items():
                    if not isinstance(key, str):
                        raise ValueError("JSON object keys must be strings")
                    validate(child, ancestors)
            else:
                for child in item:
                    validate(child, ancestors)
        finally:
            ancestors.remove(identity)

    validate(value, set())
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
