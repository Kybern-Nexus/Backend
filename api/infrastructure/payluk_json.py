"""Stable lossless JSON for signed provider facts and encrypted snapshots."""

import json
from decimal import Decimal


def canonical(value):
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k) + ":" + canonical(value[k]) for k in sorted(value)) + "}"
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Invalid provider number")
        return str(value)
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
