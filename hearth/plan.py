"""Experimental deterministic Hearth brief; no network, files, or agent."""
import hashlib
import json
import re
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

LIMIT = 16384
ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")

class InvalidInput(ValueError):
    pass

def reject_constant(value):
    raise InvalidInput("non-finite number")

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidInput("duplicate key: " + key)
        result[key] = value
    return result

def keys(value, expected, field):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise InvalidInput(field + ": unexpected or missing fields")

def number(value, field, low, high, positive=False):
    if not isinstance(value, Decimal) or not value.is_finite():
        raise InvalidInput(field + ": finite number required")
    if len(value.as_tuple().digits) > 18 or value.as_tuple().exponent < -9:
        raise InvalidInput(field + ": precision out of range")
    if value < low or value > high or (positive and value == 0):
        raise InvalidInput(field + ": out of range")
    return value

def ident(value, field):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise InvalidInput(field + ": invalid id")
    return value

def dec(value):
    return format(value.normalize(), "f") if value else "0"

def brief(data):
    keys(data, ("battery", "selectedLoads", "deferredLoads", "checklist"), "input")
    battery = data["battery"]
    keys(battery, ("ratedWh", "chargePct", "reservePct", "efficiencyPct"), "battery")
    b = {
        "ratedWh": number(battery["ratedWh"], "battery.ratedWh", 0, Decimal("1e9"), True),
        "chargePct": number(battery["chargePct"], "battery.chargePct", 0, 100),
        "reservePct": number(battery["reservePct"], "battery.reservePct", 0, 100),
        "efficiencyPct": number(battery["efficiencyPct"], "battery.efficiencyPct", 0, 100, True),
    }
    used = set()
    def loads(name):
        values = data[name]
        if not isinstance(values, list) or len(values) > 64:
            raise InvalidInput(name + ": expected at most 64 loads")
        result = []
        for item in values:
            keys(item, ("id", "watts", "dutyFactor"), name)
            item_id = ident(item["id"], name + ".id")
            if item_id in used:
                raise InvalidInput("duplicate load id")
            used.add(item_id)
            result.append({"id": item_id, "watts": number(item["watts"], name + ".watts", 0, Decimal("1e7")), "dutyFactor": number(item["dutyFactor"], name + ".dutyFactor", 0, 1)})
        return result
    selected = loads("selectedLoads")
    deferred = loads("deferredLoads")
    if len(selected) + len(deferred) > 64:
        raise InvalidInput("too many loads")
    checks = data["checklist"]
    if not isinstance(checks, list) or len(checks) > 64:
        raise InvalidInput("checklist: expected at most 64 items")
    seen = set()
    clean_checks = []
    for item in checks:
        keys(item, ("id", "done"), "checklist")
        item_id = ident(item["id"], "checklist.id")
        if item_id in seen or type(item["done"]) is not bool:
            raise InvalidInput("checklist: duplicate id or non-boolean status")
        seen.add(item_id)
        clean_checks.append({"id": item_id, "done": item["done"]})
    usable = b["ratedWh"] * b["chargePct"] / 100 * (1 - b["reservePct"] / 100) * b["efficiencyPct"] / 100
    def scenario(items):
        watts = sum((i["watts"] * i["dutyFactor"] for i in items), Decimal(0))
        hours = None if watts == 0 else (usable / watts).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        return {"averageW": dec(watts), "hoursRounded3": None if hours is None else dec(hours)}
    snapshot = {
        "battery": {k: dec(v) for k, v in b.items()},
        "selectedLoads": [{k: dec(v) if isinstance(v, Decimal) else v for k, v in i.items()} for i in selected],
        "deferredLoads": [{k: dec(v) if isinstance(v, Decimal) else v for k, v in i.items()} for i in deferred],
        "checklist": clean_checks,
    }
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    pending = [i["id"] for i in clean_checks if not i["done"]]
    choice = scenario(selected)
    return {"version": 1, "snapshot": snapshot, "snapshotEncoding": "json-ascii-sorted-compact-v1", "snapshotSha256": hashlib.sha256(canonical).hexdigest(), "usableWh": dec(usable), "choice": choice, "allLoads": scenario(selected + deferred), "selectedIds": [i["id"] for i in selected], "deferredIds": [i["id"] for i in deferred], "unconfirmedChecklistIds": pending, "nextStep": "choose_loads" if choice["hoursRounded3"] is None else "confirm_checklist" if pending else "review_plan", "disclaimer": "Estimate from declared values, not a promise of real autonomy or temperature."}

def main():
    from decimal import getcontext
    getcontext().prec = 80
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise InvalidInput("input too large")
        data = json.loads(raw.decode("utf-8"), parse_int=Decimal, parse_float=Decimal, parse_constant=reject_constant, object_pairs_hook=unique_object)
        print(json.dumps(brief(data), sort_keys=True, separators=(",", ":"), ensure_ascii=True))
    except (ValueError, ArithmeticError, RecursionError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
