"""Bounded textual state aliases, never a source of store coordinates."""

import re
from typing import get_args
from api.modules.commerce.fulfilment_schemas import State

STATE_ALIASES: dict[str, list[str]] = {
    "ondo": ["akure", "ondo", "owo", "ikare", "idre", "ore"],
    "lagos": [
        "lagos",
        "ikeja",
        "festac",
        "lekki",
        "vi",
        "victoria island",
        "yaba",
        "surulere",
        "ikoyi",
        "epe",
        "badagry",
        "ikorodu",
        "ajah",
        "maryland",
        "alaba",
        "amuwo-odofin",
        "amuwo odofin",
        "apapa",
        "oshodi",
        "gbagada",
        "agege",
    ],
    "fct": [
        "abuja",
        "fct",
        "garki",
        "wuse",
        "maitama",
        "asokoro",
        "kubwa",
        "gwarinpa",
        "jabi",
        "lugbe",
        "apo",
    ],
    "oyo": ["ibadan", "oyo", "ogbomoso", "iseyin", "saki", "bodija", "dugbe"],
    "rivers": ["port harcourt", "phc", "obio-akpor", "bonny", "eleme", "diobu"],
    "kano": ["kano", "dala", "fagge", "nassarawa"],
    "enugu": ["enugu", "nsukka", "ogui", "independence layout"],
    "edo": ["benin", "benin city", "ekpoma", "auchi", "urubi"],
    "delta": ["warri", "asaba", "ughelli", "sapele", "effurun", "agbor"],
    "ogun": ["abeokuta", "sagamu", "ijebu", "ota", "mowe", "ibafo"],
    "anambra": ["awka", "onitsha", "nnewi"],
    "kaduna": ["kaduna", "zaria", "kafanchan"],
    "osun": ["osogbo", "ile-ife", "ife", "ilesa", "ede"],
    "ekiti": ["ado-ekiti", "ado ekiti", "ikole"],
    "kwara": ["ilorin", "offa"],
    "imo": ["owerri", "orlu", "okigwe"],
    "abia": ["aba", "umuahia"],
    "cross river": ["calabar", "ikang"],
    "akwa ibom": ["uyo", "eket", "ikot ekpene"],
    "plateau": ["jos", "bukuru"],
    "benue": ["makurdi", "gboko", "otukpo"],
}


def canonical_state(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Choose a valid Nigerian state")
    value = value.strip()
    if not value:
        return None
    matches = {name.casefold(): name for name in get_args(State)}
    if value.casefold() not in matches:
        raise ValueError("Choose a valid Nigerian state")
    return matches[value.casefold()]


def state_aliases(name):
    return set([name.casefold(), *STATE_ALIASES.get(name.casefold(), [])])


def state_text_pattern(name):
    # ARE word boundaries prevent 'vi' matching 'University', 'aba' matching
    # 'Ibadan' and 'ore' matching 'store'. Patterns contain fixed aliases only.
    aliases = sorted(state_aliases(name), key=lambda item: (-len(item), item))
    return r"\m(?:" + "|".join(re.escape(alias) for alias in aliases) + r")\M"


def inferred_state(location):
    if not location:
        return None
    matches = [
        name
        for name in get_args(State)
        if any(
            re.search(
                r"(?<!\w)" + re.escape(alias) + r"(?!\w)", location, re.IGNORECASE
            )
            for alias in state_aliases(name)
        )
    ]
    # Conflicting city/state mentions need a merchant choice, not a guess.
    return matches[0] if len(matches) == 1 else None
