"""P6's export after a resource import, row by row against the XER that went in.  py tests/p6_resources.py sent.xer exported.xer result.json"""
import json, os, sys
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import xer
W, P = xer.read(sys.argv[1]), xer.read(sys.argv[2])
ap = json.load(open(sys.argv[3], encoding="utf-8"))["applied"]
for T in (W, P):
    print([(p["proj_short_name"], p["last_recalc_date"], p["scd_end_date"], p["act_pct_link_flag"]) for p in T["PROJECT"]], {t: len(T.get(t, [])) for t in ("TASK", "TASKPRED", "TASKRSRC", "RSRC")})
num = lambda v: xer.num(v) or 0  # noqa: E731


def group(T):
    c, n = {r["task_id"]: r["task_code"] for r in T["TASK"]}, {r["rsrc_id"]: r["rsrc_name"] for r in T["RSRC"]}
    d = {}
    for r in T["TASKRSRC"]:
        d.setdefault((c.get(r["task_id"]), n.get(r["rsrc_id"])), []).append(r)
    return {k: sorted(v, key=lambda r: (num(r["target_qty"]), num(r["act_reg_qty"]))) for k, v in d.items()}


a, z, D, ex = group(W), group(P), Counter(), {}
print("rows only in one file:", [(k, len(a.get(k, ())), len(z.get(k, ()))) for k in {*a, *z} if len(a.get(k, ())) != len(z.get(k, ()))][:5])


def cmp(where, f, k, x, y):
    ok = x[:10] == y[:10] if "date" in f or "code" in f else abs(num(x) - num(y)) <= max(0.02, abs(num(x)) * 1e-4)
    w = "updated" if k in ap else "other"
    D[(where, f, w, ok)] += 1
    if not ok:
        ex.setdefault((where, f, w), []).append((k, x, y))


for k in a:
    for x, y in zip(a[k], z.get(k, ())):
        for f in ("act_reg_qty", "remain_qty", "act_reg_cost", "remain_cost", "target_qty", "target_cost", "act_start_date", "act_end_date"):
            cmp("assignment", f, k[0], x[f], y[f])
ta, tz = ({r["task_code"]: r for r in T["TASK"]} for T in (W, P))
for k in ta:
    for f in ("status_code", "act_start_date", "act_end_date", "remain_drtn_hr_cnt", "act_work_qty", "remain_work_qty", "act_equip_qty", "remain_equip_qty"):
        cmp("activity", f, k, ta[k][f], tz[k][f])
for w in ("updated", "other"):
    print(w, "values same:", sum(v for k, v in D.items() if k[2] == w and k[3]), "different:", sum(v for k, v in D.items() if k[2] == w and not k[3]))
for k, v in sorted(ex.items()):
    print("  ", *k, len(v), v[:4])
