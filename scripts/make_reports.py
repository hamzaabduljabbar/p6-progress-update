"""Test fixture: from two REAL consecutive updates (N and N+1) write messy progress reports as a site team would,
plus an answer key. The reports carry N+1's real status; known errors are planted so we can check they're caught.

  py -I scripts/make_reports.py N.xer N+1.xer --out tests/case --seed 1
"""
import argparse
import csv
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xer  # noqa: E402

SHORT = {"temporary": "temp", "installation": "inst", "foundation": "fdn", "foundations": "fdns", "concrete": "conc",
         "electrical": "elec", "mechanical": "mech", "structure": "struct", "external": "ext", "excavation": "excav"}


def messy(name, rnd):
    w = name.split()
    k = rnd.random()
    if k < 0.25:
        w = [SHORT.get(x.lower(), x) for x in w]
    elif k < 0.45 and len(w) > 2:
        w = w[1:] + w[:1]
    elif k < 0.6 and len(w) > 3:
        w.pop(rnd.randrange(len(w)))
    elif k < 0.75 and len(w[-1]) > 4:
        x = w[-1]
        i = rnd.randrange(1, len(x) - 1)
        w[-1] = x[:i] + x[i + 1] + x[i] + x[i + 2:]
    s = " ".join(w)
    return s.lower() if rnd.random() < 0.5 else s.capitalize()


def d(x, style):
    if not x:
        return ""
    return x.strftime("%d/%m/%Y") if style == "dmy" else x.strftime("%Y-%m-%d")


def build(prev_path, next_path, out, seed=1):
    rnd = random.Random(seed)
    P, N = xer.Schedule(prev_path), xer.Schedule(next_path)
    lines = []
    for c, b in N.acts.items():
        a = P.acts.get(c)
        if not a or b["type"] in ("TT_WBS", "TT_LOE"):
            continue
        changed = (b["as"] != a["as"]) or (b["af"] != a["af"]) or abs(b["pct"] - a["pct"]) > 0.01
        if not changed:
            continue
        lines.append({"code": c, "name": b["name"], "area": b["wbs"], "as": b["as"], "af": b["af"], "pct": b["pct"],
                      "rem_d": round(b["rem_h"] / (b["hpd"] or 8), 2), "hpd": b["hpd"], "prev_as": a["as"]})
    for ln in lines:  # a site report names whichever level (villa, floor, zone) tells same-named work apart
        same = [x for x in N.acts.values() if x["name"] == ln["name"] and x["code"] != ln["code"]]
        path = N.acts[ln["code"]]["path"]
        ln["area"] = next((p for p in path if not any(p in x["path"] for x in same)), ln["area"])
    rnd.shuffle(lines)
    key = {"data_date": N.data_date.strftime("%Y-%m-%d"), "truth": {}, "planted": []}
    for ln in lines:
        key["truth"][ln["code"]] = {"as": d(ln["as"], "iso"), "af": d(ln["af"], "iso"), "pct": ln["pct"],
                                    "rem_d": ln["rem_d"] if not ln["af"] else 0.0}
    for ln in lines:
        ln["src"] = "sub" if rnd.random() < 0.5 else "site"
        ln["give_id"] = ln["src"] == "sub" and rnd.random() < 0.8
        ln["give_rem"] = not ln["af"] and rnd.random() < 0.7
        ln["restate_as"] = ln["prev_as"] is not None and ln["src"] == "sub"
    # planted errors on distinct lines
    pool = list(lines)
    rnd.shuffle(pool)
    dd = N.data_date

    def take(cond):
        for i, ln in enumerate(pool):
            if cond(ln):
                return pool.pop(i)
        return None
    from datetime import timedelta
    plants = [
        ("actual after data date", lambda l: l["af"] is not None, lambda l: l.update(af=dd + timedelta(days=6))),
        ("finish before start", lambda l: l["af"] is not None and l["as"] is not None and l["prev_as"] is None,
         lambda l: l.update(af=l["as"] - timedelta(days=3))),
        ("100% with no finish", lambda l: l["af"] is None and l["as"] is not None, lambda l: l.update(pct=100.0, af=None, give_rem=False)),
        ("actual changed", lambda l: l["prev_as"] is not None and l["src"] == "sub",
         lambda l: l.update(as_=l["prev_as"] - timedelta(days=7))),
        ("sources disagree", lambda l: l["af"] is None and l["as"] is not None and 5 < l["pct"] < 85, None),
        ("no report", lambda l: l["prev_as"] is not None and l["af"] is None, None),
    ]
    dup, drop = None, None
    for check, cond, act in plants:
        ln = take(cond)
        if not ln:
            continue
        key["planted"].append({"code": ln["code"], "check": check})
        if check == "sources disagree":
            dup = dict(ln, src="site" if ln["src"] == "sub" else "sub", pct=ln["pct"] + 15, give_id=False)
        elif check == "no report":
            drop = ln
        else:
            act(ln)
            if check == "actual changed":
                ln["as"], ln["restate_as"] = ln.pop("as_"), True
    if dup:
        lines.append(dup)
    if drop:
        lines.remove(drop)
    os.makedirs(out, exist_ok=True)
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Progress"
    ws.append(["Subcontractor progress return"])
    ws.append([f"Week ending {dd.strftime('%d %b %Y')}"])
    ws.append(["Activity ID", "Description", "% Complete", "Actual Start", "Actual Finish", "Days Left", "Comments"])
    with open(os.path.join(out, "site-meeting.csv"), "w", newline="", encoding="utf-8") as fh:
        cw = csv.writer(fh)
        n_sub, n_site = 3, 1  # last header row in each report
        key["lines"] = {}
        cw.writerow(["Area", "Work item", "Status", "Progress", "Started", "Completed", "Remaining days", "Notes"])
        for ln in lines:
            pct = round(ln["pct"])
            rem = ln["rem_d"] if ln["give_rem"] else ""
            if ln["src"] == "sub":
                n_sub += 1
                key["lines"][f"subcontractor:{n_sub}"] = ln["code"]
                ws.append([ln["code"] if ln["give_id"] else "", messy(ln["name"], rnd) if not ln["give_id"] else ln["name"], pct,
                           ln["as"] if (ln["prev_as"] is None or ln["restate_as"]) else None, ln["af"], rem or None, ""])
            else:
                n_site += 1
                key["lines"][f"site-meeting:{n_site}"] = ln["code"]
                st = "Complete" if ln["af"] else "In progress"
                cw.writerow([ln["area"], messy(ln["name"], rnd), st, f"{pct}%", d(ln["as"], "dmy") if ln["prev_as"] is None else "",
                             d(ln["af"], "dmy"), rem, ""])
    wb.save(os.path.join(out, "subcontractor.xlsx"))
    with open(os.path.join(out, "key.json"), "w", encoding="utf-8") as fh:
        json.dump(key, fh, indent=1)
    return key


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("prev")
    ap.add_argument("next")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    k = build(a.prev, a.next, a.out, a.seed)
    print(f"{len(k['truth'])} progressed activities, planted {[p['check'] for p in k['planted']]}")
