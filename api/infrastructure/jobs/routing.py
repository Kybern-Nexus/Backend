"""One routing policy shared by SQL outbox selection and broker publication."""

LANES = ("critical", "dialogue", "notifications", "search", "dead_letter")
RULES = (
    ("dialogue", ("dialogue.",), ()),
    ("notifications", ("notifications.", "commerce.receipt.remind_"), ()),
    ("search", (), ("catalog.project",)),
    ("dead_letter", (), ("system.dead_letter",)),
)


def event_lane(event_type):
    for lane, prefixes, exact in RULES:
        if event_type.startswith(prefixes) or event_type in exact:
            return lane
    return "critical"


def lane_condition(column, lane):
    from sqlalchemy import false, not_, or_

    if lane not in LANES:
        raise ValueError("Unknown publication lane")
    conditions = {
        name: or_(
            *(column.startswith(prefix, autoescape=True) for prefix in prefixes),
            column.in_(exact) if exact else false(),
        )
        for name, prefixes, exact in RULES
    }
    return not_(or_(*conditions.values())) if lane == "critical" else conditions[lane]
