"""dashboard.html: one offline page showing what this update did and what the planner still has to answer.

Answers typed on the page are saved as answers.json; `update.py --answers answers.json` reads them like the workbook's.
"""
import json
import os
from datetime import datetime

LEVELS = range(1, 6)


def _d(v):
    return v.strftime("%Y-%m-%d") if isinstance(v, datetime) else v


def _levels(sch, codes):
    """WBS levels worth charting; the first one that splits these activities into 6 or more areas is the default."""
    out, start = [], 0
    for lv in LEVELS:
        n = len({sch.acts[c]["path"][::-1][lv] for c in codes if len(sch.acts[c]["path"]) > lv})
        if n > 1:
            out.append({"level": lv, "areas": n})
    for i, x in enumerate(out):
        if x["areas"] >= 6:
            start = i
            break
    return out, start


def data(sch, dd, applied, exc, qs, matches, hrs, ans, given, out):
    acts = sch.acts
    due = [e["code"] for e in exc if e["check"] == "not started, was due"]
    asked = {q["key"][4:] for q in qs if q["key"].startswith("act:")}
    seen = set(applied) | asked | {e["code"] for e in exc if e["code"] in acts} | {c for q in qs for c, _ in q.get("cands") or []} \
        | {h["code"] for h in hrs} | {m["matched"] for m in matches if m["matched"]}
    info = {}
    for c in sorted(x for x in seen if x in acts):
        a, hpd = acts[c], acts[c]["hpd"] or 8
        n = applied.get(c)
        info[c] = {"name": a["name"], "path": a["path"][::-1][1:], "status": a["status"], "as": _d(a["as"]), "af": _d(a["af"]), "pct": a["pct"],
                   "days": round(a["rem_h"] / hpd, 2), "es": _d(a["es"]), "float": None if a["tf_h"] is None else round(a["tf_h"] / hpd, 1),
                   "new": n and {"status": n["status"], "as": _d(n["as"]), "af": _d(n["af"]), "pct": round(n["pct"], 2),
                                 "days": None if n["rem_h"] is None else round(n["rem_h"] / hpd, 2), "src": n["src"]}}
    charted = set(applied) | asked | {c for c in due if c in acts}
    levels, start = _levels(sch, charted)
    lines = {}
    for m in matches:
        n = m["_line"]
        lines[f"line:{m['source']}:{m['row']}"] = {"name": m["reported"], "area": m["area"], "source": m["source"], "row": m["row"], "quote": n.get("quote") or "",
                                                   "as": _d(n["as"]), "af": _d(n["af"]), "pct": n["pct"], "rem": n["rem"]}
    return {
        "project": sch.name, "file": os.path.basename(sch.path), "last": _d(sch.data_date), "date": _d(dd),
        "xer": os.path.exists(os.path.join(out, "import-into-p6.xer")),
        "acts": info, "codes": [[c, a["name"]] for c, a in acts.items()],
        "groups": {"updated": sorted(set(applied) - asked), "asked": sorted(asked), "due": sorted({c for c in due if c in acts} - asked - set(applied))},
        "levels": levels, "level": start,
        "questions": [{"key": q["key"], "code": q["code"], "text": q["question"], "impact": q["impact"], "cands": [[c, v, q.get("place", {}).get(c, "")] for c, v in q.get("cands") or []],
                       "line": lines.get(q["key"]), "status": q["question"].startswith("The report says")} for q in qs],
        "problems": exc,
        "matches": [{k: m[k] for k in ("source", "row", "reported", "area", "matched", "name", "confidence", "why")} for m in matches],
        "hours": list(hrs),
        # answers this run already used: carried into the next answers.json so no round loses an earlier one
        "carried": {"questions": {k: {f: str(_d(v[s])) for f, s in (("a_id", "id"), ("a_start", "as"), ("a_finish", "af"), ("a_pct", "pct"), ("a_days", "rem")) if v[s] is not None}
                                  | ({"a_none": "x"} if v["none"] else {}) for k, v in ans.items()},
                    "hours": given},
    }


def write(out, d):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "dashboard.html"), encoding="utf-8") as fh:
        page = fh.read()
    # report text is untrusted: '<' never reaches the HTML parser from the data
    blob = json.dumps(d, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    path = os.path.join(out, "dashboard.html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(page.replace("/*DATA*/null", blob, 1))
    return path


def load_answers(path):
    """answers.json from the page. Anything that isn't one stops the run."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except ValueError as e:
        raise SystemExit(f"{path}: not a readable answers file ({e})")
    if not isinstance(d, dict) or not all(isinstance(d.get(k), list) and all(isinstance(r, dict) for r in d[k]) for k in ("questions", "hours")):
        raise SystemExit(f"{path}: not an answers file saved by the dashboard")
    return d


def check_answers(path, sch, dd):
    """Answers belong to one project and one data date: last month's file must not be used by mistake."""
    d = load_answers(path)
    if (d.get("project"), d.get("date")) != (sch.name, _d(dd)):
        raise SystemExit(f"{path} is for {d.get('project')} at {d.get('date')}, this update is {sch.name} at {_d(dd)}")
