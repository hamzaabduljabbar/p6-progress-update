"""Planner questions: rank them by how far the project finish could slip if they're left unanswered, and read the answers back.

The estimate, per activity: P6 can't put unreported work before the new data date, so it slips from its last forecast start to
the data date. What the activity's total float (last update) doesn't absorb moves the finish. One question at a time, working
days, no network recalculation: it is for ordering the questions, P6 still calculates the dates.
"""
import re
from datetime import date, datetime, timedelta

import dashboard

FIELDS = ["n", "impact", "activity", "question", "candidates", "a_id", "a_start", "a_finish", "a_pct", "a_days", "a_none", "key"]
LABELS = ["#", "Finish could slip (working days)", "Activity", "Question", "Could be (still open; days the finish could slip)", "ANSWER: Activity ID",
          "ANSWER: Actual start", "ANSWER: Actual finish", "ANSWER: % complete", "ANSWER: Days left",
          "ANSWER: x = nothing to record", "key (don't edit)"]


def _hours(block):
    h = 0.0
    for a, b, c, d in re.findall(r"s\|(\d\d):(\d\d)\|f\|(\d\d):(\d\d)", block):
        s, f = int(a) * 60 + int(b), int(c) * 60 + int(d)
        h += (f - s if f > s else f + 1440 - s) / 60
    return h


def _blocks(text, pattern):
    marks = list(re.finditer(pattern, text))
    for i, m in enumerate(marks):
        yield int(m.group(1)), _hours(text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)])


def workday(clndr_data):
    """P6 calendar text -> function(date) -> is it a working day (weekdays plus dated exceptions)."""
    head, _, exc = (clndr_data or "").partition("Exceptions()")
    week = dict(_blocks(head.split("VIEW(", 1)[0], r"\(0\|\|([1-7])\(\)"))
    if not any(week.values()):
        week = {d: 8 for d in range(2, 7)}
    special = {date(1899, 12, 30) + timedelta(days=n): h for n, h in _blocks(exc, r"\(0\|\|\d+\(d\|(\d+)\)")}
    return lambda d: (special[d] if d in special else week.get(d.isoweekday() % 7 + 1, 0)) > 0


def slip(a, dd, is_work):
    """Working days the finish could move if activity `a` stays as it was in the last update."""
    if a["status"] == "TK_Complete" or not a["es"] or a["es"].date() >= dd.date():
        return 0.0
    d, n = a["es"].date(), 0
    while d < dd.date():
        n += is_work(d)
        d += timedelta(days=1)
    return max(0.0, round(n - (a["tf_h"] or 0) / (a["hpd"] or 8), 1))


def rank(qs):
    """Biggest possible slip first; a line that matches nothing (slip unknown) goes after the ones known to matter."""
    return sorted(qs, key=lambda q: (0, -q["impact"]) if q["impact"] else ((1, 0) if q["impact"] is None else (2, 0)))


def rows(qs):
    out = []
    for i, q in enumerate(qs, 1):
        c = q.get("cands") or []
        txt = "; ".join(f"{k} {q['place'].get(k, '')}".strip() + f" ({v:g})" for k, v in c[:12]) + (f" +{len(c) - 12} more" if len(c) > 12 else "")
        out.append([i, "?" if q["impact"] is None else q["impact"], q["code"], q["question"], txt] + [None] * 6 + [q["key"]])
    return out


def _answer_rows(path):
    """Rows of the workbook's Questions sheet, or of the dashboard's answers.json, as dicts."""
    if str(path).lower().endswith(".json"):
        return dashboard.load_answers(path)["questions"]
    import openpyxl
    it = openpyxl.load_workbook(path, data_only=True)["Questions"].iter_rows(values_only=True)
    f = list(next(it))
    if "key" not in f:
        raise SystemExit(f"{path}: the Questions sheet has no key column. Use the workbook this tool wrote.")
    next(it)
    return [dict(zip(f, r)) for r in it]


def read_answers(path, pdate, ppct, pdays):
    """Questions sheet with the ANSWER columns filled in -> {key: answer}. An unreadable answer stops the run."""
    it = _answer_rows(path)
    out = {}
    for r in it:
        filled = {k: r.get(k) for k in FIELDS if k.startswith("a_") and str(r.get(k) if r.get(k) is not None else "").strip()}
        if not filled or not r.get("key"):
            continue
        # a line question that names one activity is about that activity unless the planner says otherwise
        a = {"id": str(filled.get("a_id") or (r.get("activity") if str(r["key"]).startswith("line:") else "") or "").strip() or None, "none": "a_none" in filled}
        for k, src, conv in (("as", "a_start", pdate), ("af", "a_finish", pdate), ("pct", "a_pct", ppct), ("rem", "a_days", pdays)):
            a[k] = conv(filled[src]) if src in filled else None
            if src in filled and a[k] is None:
                raise SystemExit(f"Question {r.get('n')}: can't read the answer '{filled[src]}'")
        if a["none"] and len(filled) > 1:
            raise SystemExit(f"Question {r.get('n')}: marked 'nothing to record' but also has other answers")
        if str(r["key"]).startswith("line:") and not a["none"] and not a["id"]:
            raise SystemExit(f"Question {r.get('n')}: give the Activity ID this report line belongs to")
        out[str(r["key"])] = a
    return out
