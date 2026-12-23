"""Labour, equipment and material units (and their costs) for the activities being updated.

Site reports rarely give hours. P6 estimates them only where the project says so, and these rules follow P6's own
(Oracle help, Project Details > Calculations; checked on real XERs):
  finished                               actual = planned, remaining 0      (setting on, or a Units % activity)
  in progress, setting on                actual = planned x duration %      (fixed-duration types)
  in progress, Units % activity          actual = reported % x at completion
Anything else is not guessed: last month's actual units stay and the planner is asked. That covers the setting being off,
units that were typed in by hand, and resource curves. A planner's own figure always wins.
"""
import dashboard
from xer import num

SETTING = "Recalculate Actual Units and Cost when duration % complete changes"
FIELDS = ["n", "status", "activity", "name", "resource", "kind", "planned", "last_actual", "actual", "remaining", "basis", "a_actual", "key"]
LABELS = ["#", "Status", "Activity", "Name", "Resource", "Type", "Planned units", "Actual units (last update)", "Actual units (new)", "Remaining units",
          "Where the new figure comes from", "ANSWER: Actual units to date", "key (don't edit)"]
KIND = {"RT_Labor": "Labour", "RT_Equip": "Equipment", "RT_Mat": "Material"}


def _n(r, k):
    return num(r.get(k), 0.0) or 0.0


def same(a, b):
    return abs(a - b) <= max(0.02, abs(b) * 0.005)


def _estimate(sch, a, n, r, planned, act, rem):
    """-> (actual units or None, basis)"""
    fin, atc, od = bool(n["af"]), act + rem, a["orig_h"]
    units_pct, on = a["pct_type"] == "CP_Units", sch.act_pct_link
    if a["status"] == "TK_Complete":
        return act, "already finished last update: kept"
    if _n(r, "act_ot_qty") or any(r.get(k) for k in ("target_crv", "remain_crv", "actual_crv")):
        return None, "has overtime or a manual curve"
    if units_pct and atc:
        return (atc, "finished: all units used (Units %)") if fin else (atc * n["pct"] / 100, f"estimate: reported {n['pct']:g}% of {atc:g} (Units %)")
    if not on:
        return None, f"P6 setting '{SETTING}' is off"
    if a["dur_type"] not in ("DT_FixedDrtn", "DT_FixedDUR2"):
        return None, "P6 only estimates units on fixed-duration activities"
    last = max(0.0, 1 - a["rem_h"] / od) if od and a["status"] == "TK_Active" else 0.0
    if not same(atc, planned) or (not r.get("curv_id") and not same(act, planned * last)):
        return None, "last update's units don't follow P6's estimate, so they were typed in"
    if fin:
        return planned, "estimate: finished, so planned units"
    if r.get("curv_id"):
        return None, "has a resource curve"
    if not od or n["rem_h"] is None:
        return None, "no remaining duration to work from"
    p = max(0.0, 1 - n["rem_h"] / od)
    return planned * p, f"estimate: planned x {100 * p:.0f}% duration"


def lump(sch, ids):
    """Labour or equipment units typed straight onto an activity that has no resource assigned: same rules, no assignment row."""
    has = {r["task_id"] for r in sch.rsrc}
    for i, c in ids.items():
        for word, kind in (("work", "RT_Labor"), ("equip", "RT_Equip")):
            q = {k: num(sch.acts[c]["units"][f"{k}_{word}_qty"], 0.0) or 0.0 for k in ("target", "act", "remain")}
            if i not in has and any(q.values()):
                yield {"taskrsrc_id": f"task:{i}:{word}", "task_id": i, "rsrc_id": "(no resource assigned)", "rsrc_type": kind,
                       "target_qty": q["target"], "act_reg_qty": q["act"], "remain_qty": q["remain"]}


def plan(sch, applied, answers=None):
    """-> one row per resource assignment on an updated activity. need=True: the actual units still have to come from the planner."""
    ids, out, answers = {sch.acts[c]["id"]: c for c in applied}, [], answers or {}
    for r in [*sch.rsrc, *lump(sch, ids)]:
        c = ids.get(r["task_id"])
        if not c:
            continue
        a, n, key = sch.acts[c], applied[c], r["taskrsrc_id"]
        planned, act, rem = _n(r, "target_qty"), _n(r, "act_reg_qty"), _n(r, "remain_qty")
        new, basis = _estimate(sch, a, n, r, planned, act, rem)
        need = new is None
        if key in answers:
            new, basis, need = answers[key] - _n(r, "act_ot_qty"), "planner", False
        elif need:
            new, basis = act, f"NOT UPDATED: {basis}"
        rd0, rd1 = a["rem_h"], n["rem_h"]
        if n["af"]:
            left = 0.0
        elif not need and a["dur_type"] in ("DT_FixedDUR2", "DT_FixedQty") or a["pct_type"] == "CP_Units":
            left = max(0.0, act + rem - new)  # fixed units: what isn't used is left
        elif a["dur_type"] in ("DT_FixedDrtn", "DT_FixedRate") and rd0 and rd1 is not None:
            left = rem * rd1 / rd0  # fixed units/time: the same crew for the days left
        else:
            left = rem
        # money at the assignment's own rate; the stored price is blank when P6 takes it from the resource
        c0, m0 = _n(r, "act_reg_cost"), _n(r, "remain_cost")
        rate = (c0 + m0) / (act + rem) if act + rem else _n(r, "target_cost") / planned if planned else _n(r, "cost_per_qty")
        rate_rem = m0 / rem if rem else rate
        out.append({"key": key, "code": c, "name": a["name"], "resource": sch.rsrc_name.get(r.get("rsrc_id")) or r.get("rsrc_id") or "(role)",
                    "kind": r.get("rsrc_type", ""), "planned": planned, "last_actual": act, "actual": new, "remaining": left, "basis": basis, "need": need,
                    "act_cost": c0 + (new - act) * rate_rem, "rem_cost": left * rate_rem, "finished": bool(n["af"]), "rem_h": rd1})
    return out


def money_open(sch, applied):
    """Finished activities that still carry expense money P6 has as remaining: the tool doesn't touch expenses."""
    done = {sch.acts[c]["id"]: c for c, n in applied.items() if n["af"]}
    return sorted({done[e["task_id"]] for e in sch.expenses if e.get("task_id") in done and _n(e, "remain_cost")})


def rows(plan_):
    order = sorted(plan_, key=lambda h: (not h["need"], h["code"]))
    return [[i, "HOURS NEEDED" if h["need"] else "ok", h["code"], h["name"], h["resource"], KIND.get(h["kind"], h["kind"]), round(h["planned"], 2),
             round(h["last_actual"], 2), round(h["actual"], 2), round(h["remaining"], 2), h["basis"], None, h["key"]] for i, h in enumerate(order, 1)]


def read_answers(path):
    """Hours sheet, ANSWER column -> {assignment key: actual units to date}. An unreadable figure stops the run."""
    if str(path).lower().endswith(".json"):
        it = dashboard.load_answers(path)["hours"]
    else:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        if "Hours" not in wb.sheetnames:
            return {}
        it = wb["Hours"].iter_rows(values_only=True)
        f = list(next(it))
        next(it, None)
        it = [dict(zip(f, r)) for r in it]
    out = {}
    for r in it:
        v = r.get("a_actual")
        if v is None or not str(v).strip() or not r.get("key"):
            continue
        try:
            x = float(str(v).replace(",", "").strip())
        except ValueError:
            x = -1.0
        if not 0 <= x < 1e9:
            raise SystemExit(f"Hours row {r.get('n')} ({r.get('activity')}, {r.get('resource')}): can't read the answer '{v}'. Give total units to date, as a number.")
        if x < float(r.get("last_actual") or 0) - 0.01:
            raise SystemExit(f"Hours row {r.get('n')} ({r.get('activity')}, {r.get('resource')}): {x:g} is less than last update's {r['last_actual']:g}. Give the total to date, not this month's.")
        out[str(r["key"])] = x
    return out
