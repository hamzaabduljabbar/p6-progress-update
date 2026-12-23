"""The one-file XER on resource-loaded schedules, field by field against P6's own record.

  py tests/hours_xer.py file.xer            wind started work back to "not started", update it with the tool, compare with the original
  py tests/hours_xer.py before.xer after.xer  a real pair: status and actual hours of the later file go in as the report and the Hours answers
"""
import os, sys, tempfile
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hours, p6_update_xer, verify, xer, json

tmp = tempfile.mkdtemp()


def edit(src, dst, fn):
    """Rewrite rows of an XER: fn(table, row dict) -> row dict or None to drop it."""
    out, t, f = [], None, []
    for line in open(src, "rb").read().decode("latin-1").split("\n"):
        p = line.rstrip("\r").split("\t")
        if p[0] == "%T":
            t = p[1]
        elif p[0] == "%F":
            f = p[1:]
        elif p[0] == "%R":
            r = fn(t, dict(zip(f, p[1:] + [""] * (len(f) - len(p) + 1))))
            if r is None:
                continue
            line = "\t".join(["%R"] + [r[k] for k in f]) + "\r"
        out.append(line)
    open(dst, "wb").write("\n".join(out).encode("latin-1"))
    return dst


def one_project(src, pid):
    return edit(src, os.path.join(tmp, f"one-{pid}.xer"), lambda t, r: None if r.get("proj_id") not in (None, "", pid) and t not in ("CALENDAR", "RSRC") else r)


def status(S, L):
    """What the later file says, for activities whose status or remaining moved."""
    out = {}
    for c, b in L.acts.items():
        a = S.acts.get(c)
        if a and b["as"] and a["type"] not in ("TT_WBS", "TT_LOE") and (a["status"], a["as"], a["af"], a["rem_h"]) != (b["status"], b["as"], b["af"], b["rem_h"]):
            out[c] = {"status": b["status"], "as": b["as"], "af": b["af"], "ef": None, "pct": 100.0 if b["af"] else max(0, 100 * (1 - b["rem_h"] / b["orig_h"])) if b["pct_type"] == "CP_Drtn" and b["orig_h"] else b["pct"], "rem_h": 0.0 if b["af"] else b["rem_h"], "src": "", "rem_note": ""}
    return out


src = sys.argv[1]
if len(sys.argv) == 2:
    raw = xer.read(src)
    live = {r["task_id"] for r in raw["TASK"] if r["status_code"] != "TK_NotStart" and r["complete_pct_type"] == "CP_Drtn"}

    def back(t, r):
        if t == "TASK" and r["task_id"] in live:
            r.update(status_code="TK_NotStart", act_start_date="", act_end_date="", remain_drtn_hr_cnt=r["target_drtn_hr_cnt"], act_work_qty="0", act_equip_qty="0",
                     remain_work_qty=r["target_work_qty"], remain_equip_qty=r["target_equip_qty"], phys_complete_pct="0", act_this_per_work_qty="0", act_this_per_equip_qty="0")
        if t == "TASKRSRC" and r["task_id"] in live:
            r.update(act_start_date="", act_end_date="", act_reg_qty="0", act_reg_cost="0", remain_qty=r["target_qty"], remain_cost=r["target_cost"],
                     act_this_per_qty="0", act_this_per_cost="0")
        return r
    before, after = edit(src, os.path.join(tmp, "back.xer"), back), src
    S, L, given = xer.Schedule(before), xer.Schedule(after), {}
else:
    pid = lambda f: next(p["proj_id"] for p in xer.read(f)["PROJECT"][::-1] if p["export_flag"] == "Y")  # noqa: E731
    before, after = (one_project(f, pid(f)) for f in sys.argv[1:3])
    S, L = xer.Schedule(before), xer.Schedule(after)
    key = lambda T, r, by: (by.get(r["task_id"]), T.rsrc_name.get(r["rsrc_id"]))  # noqa: E731
    ids = [{a["id"]: c for c, a in T.acts.items()} for T in (S, L)]
    later = {key(L, r, ids[1]): float(r["act_reg_qty"]) for r in L.rsrc}
    given = {r["taskrsrc_id"]: later[key(S, r, ids[0])] for r in S.rsrc if key(S, r, ids[0]) in later}
ap = status(S, L)
if len(sys.argv) > 2:  # with no answers at all nothing may be invented
    for h in hours.plan(S, ap):
        assert h["need"] and h["actual"] == h["last_actual"], h
hrs = hours.plan(S, ap, {k: v for k, v in given.items()})
dst = os.path.join(tmp, "import-into-p6.xer")
p6_update_xer.write(before, dst, S, L.data_date, ap, hrs)
M, P = xer.read(dst), xer.read(after)
tasks = {k: {r["task_code"]: r for r in T["TASK"]} for k, T in (("m", M), ("p", P))}
n, ex = Counter(), {}


def cmp(what, f, x, y):
    fx, fy = xer.num(x), xer.num(y)
    ok = abs((fx or 0) - (fy or 0)) <= max(0.02, abs(fy or 0) * 0.005) if fx is not None or fy is not None else x[:10] == y[:10]
    n[(f"{what}.{f}", ok)] += 1
    if not ok:
        ex.setdefault(f"{what}.{f}", []).append((x, y))


need = {h["code"] for h in hrs if h["need"]}
for c in ap:
    if c in need:
        n[("activities asked about", True)] += 1
        continue
    for f in ("status_code", "act_start_date", "act_end_date", "remain_drtn_hr_cnt", "act_work_qty", "remain_work_qty", "act_equip_qty", "remain_equip_qty"):
        cmp("TASK", f, tasks["m"][c][f], tasks["p"][c][f])
code = {k: {r["task_id"]: r["task_code"] for r in T["TASK"]} for k, T in (("m", M), ("p", P))}
name = {k: {r["rsrc_id"]: r["rsrc_short_name"] for r in T["RSRC"]} for k, T in (("m", M), ("p", P))}


def group(k, T):
    g = {}
    for r in T["TASKRSRC"]:
        g.setdefault((code[k].get(r["task_id"]), name[k].get(r["rsrc_id"])), []).append(r)
    return g


gm, gp = group("m", M), group("p", P)
for k in gm:
    if k[0] in ap and k[0] not in need and len(gm[k]) == len(gp.get(k, ())):
        for x, y in zip(gm[k], gp[k]):
            for f in ("act_reg_qty", "remain_qty", "act_reg_cost", "remain_cost", "act_start_date", "act_end_date", "act_this_per_qty"):
                cmp("TASKRSRC", f, x[f], y[f])
stray = sum(a != b for a, b in zip(open(before, "rb").read().split(b"\n"), open(dst, "rb").read().split(b"\n"))) - len(ap) - sum(not h['key'].startswith('task:') for h in hrs) - 1
res = os.path.join(tmp, "result.json")
json.dump({"applied": {c: {k: (str(v) if hasattr(v, "year") else v) for k, v in a.items()} for c, a in ap.items()}, "hours": hrs}, open(res, "w"))
_, bad, touched = verify.verify(before, dst, res)
print(f"{os.path.basename(src)}: {len(ap)} activities, {len(hrs)} assignments, {sum(h['need'] for h in hrs)} asked, lines changed that shouldn't be: {max(0, stray)}, verify: {len(bad)} bad {len(touched)} touched")
for (f, ok), v in sorted(n.items()):
    if not ok:
        print(f"   {f}: {v} differ of {v + n[(f, True)]}", ex[f][:3])
print(*[("   verify:", *b) for b in bad if b[0] not in need][:3], sep="\n")
print("   fields equal to P6's record:", sum(v for (f, ok), v in n.items() if ok and f != "activities asked about"))
