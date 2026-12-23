"""Do the hours rules give back the units P6 itself stored? Real resource-loaded XERs, no reports involved.

Each started activity is wound back to "not started" (actual 0, all planned units remaining), then hours.plan is asked to bring it to the
status P6 has, using P6's own dates, % and remaining duration. The answer is compared with the units, costs and totals P6 stored.
  py tests/hours_check.py file.xer
"""
import os, sys, tempfile
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hours, p6_update_xer, xer

f = sys.argv[1]
S = xer.Schedule(f)
if len(xer.read(f)["PROJECT"]) > 1:
    raise SystemExit(f"{os.path.basename(f)}: more than one project, not used")
raw = {r["task_id"]: r for r in xer.read(f)["TASK"]}
truth = {r["taskrsrc_id"]: dict(r) for r in S.rsrc}
applied = {}
for c, a in S.acts.items():
    if a["status"] == "TK_NotStart" or not a["as"]:
        continue
    units = [truth[r["taskrsrc_id"]] for r in S.rsrc if r["task_id"] == a["id"]] if a["pct_type"] == "CP_Units" else []
    act, rem = (sum(hours._n(r, k) for r in units if r["rsrc_type"] != "RT_Mat") for k in ("act_reg_qty", "remain_qty"))
    pct = 100.0 if a["af"] else 100 * act / (act + rem) if act + rem else a["pct"]
    applied[c] = {"status": a["status"], "as": a["as"], "af": a["af"], "ef": None, "pct": pct, "rem_h": 0.0 if a["af"] else a["rem_h"], "src": ""}
ids = {S.acts[c]["id"] for c in applied}
for c in applied:
    S.acts[c].update(status="TK_NotStart", rem_h=S.acts[c]["orig_h"])
    S.acts[c]["as"] = S.acts[c]["af"] = None
for r in S.rsrc:
    if r["task_id"] in ids:
        r.update(remain_qty=r["target_qty"], remain_cost=r["target_cost"], act_reg_qty="0", act_reg_cost="0")
n, bad = Counter(), []
for h in hours.plan(S, applied):
    t = truth[h["key"]]
    k = "finished" if h["finished"] else "in progress"
    if h["need"]:
        n[k + ": asked"] += 1
        continue
    ok = hours.same(h["actual"], hours._n(t, "act_reg_qty")) and (h["finished"] or hours.same(h["remaining"], hours._n(t, "remain_qty")))
    n[k + (": same as P6" if ok else ": DIFFERENT")] += 1
    if not ok:
        bad.append((h["code"], h["basis"], round(h["planned"], 1), round(h["actual"], 2), t["act_reg_qty"], round(h["remaining"], 2), t["remain_qty"]))
print(os.path.basename(f), "setting on" if S.act_pct_link else "setting off", dict(n))
for b in bad[:5]:
    print("    ", *b)
