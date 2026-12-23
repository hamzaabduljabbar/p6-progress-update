"""Writes example/: a made-up three-villa job in the full P6 table layout, an Excel return and a written site report.

  py tests/make_example.py <xer_template.json>        (template: boq-schedule/data/xer_template.json)
"""
import os, sys, tempfile
from datetime import datetime, timedelta
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import openpyxl, p6_layout

OUT = os.path.join(ROOT, "example")
DD = datetime(2026, 6, 1, 8)
STEPS = [("Excavation", 8), ("Foundations", 14), ("Ground floor slab", 7), ("Blockwork", 20), ("Roof slab", 14), ("Plastering", 18)]
T0 = {"A": datetime(2026, 5, 4, 8), "B": datetime(2026, 5, 22, 8), "C": datetime(2026, 6, 3, 8)}
day = "".join(f"(0||{d}()((0||0(s|08:00|f|12:00)())(0||1(s|13:00|f|17:00)())))" for d in range(1, 8))
CAL = f"(0||CalendarData()((0||DaysOfWeek()({day}))(0||VIEW(ShowTotal|N)())(0||Exceptions()())))"
s = lambda d: d.strftime("%Y-%m-%d %H:%M")  # noqa: E731
last = lambda a, n: a + timedelta(days=n - 1, hours=9)  # noqa: E731

tasks, links, tid, ends = [], [], 100, {}
for v, start in T0.items():
    at, prev = start, None
    for k, (name, n) in enumerate(STEPS, 1):
        tid += 1
        fin = last(at, n)
        t = {"task_id": tid, "proj_id": 1, "wbs_id": 10 + "ABC".index(v), "clndr_id": 1, "task_code": f"V{v}-{k}0", "task_name": name, "task_type": "TT_Task",
             "complete_pct_type": "CP_Phys", "target_drtn_hr_cnt": n * 8, "target_start_date": s(at), "target_end_date": s(fin), "phys_complete_pct": 0}
        if fin < DD:
            t.update(status_code="TK_Complete", act_start_date=s(at), act_end_date=s(fin), remain_drtn_hr_cnt=0, phys_complete_pct=100, total_float_hr_cnt="",
                     **{f: "" for f in ("restart_date", "reend_date", "rem_late_start_date", "rem_late_end_date")})
        elif at < DD:
            left = (fin.date() - DD.date()).days + 1
            t.update(status_code="TK_Active", act_start_date=s(at), remain_drtn_hr_cnt=left * 8, phys_complete_pct=round(100 * (n - left) / n), restart_date=s(DD), reend_date=s(fin))
        else:
            t.update(status_code="TK_NotStart", remain_drtn_hr_cnt=n * 8, restart_date=s(at), reend_date=s(fin))
        t.update(early_start_date=s(at), early_end_date=s(fin))
        tasks.append(t)
        ends[v] = fin
        if prev:
            links.append((tid, prev))
        prev, at = tid, datetime.combine(fin.date() + timedelta(days=1), DD.time())
finish = max(ends.values())
for t in tasks:
    if t["status_code"] != "TK_Complete":
        fl = (finish.date() - ends[t["task_code"][1]].date()).days
        late = lambda k: s(datetime.strptime(t[k], "%Y-%m-%d %H:%M") + timedelta(days=fl))  # noqa: B023,E731
        t.update(total_float_hr_cnt=fl * 8, late_start_date=late("early_start_date"), late_end_date=late("early_end_date"),
                 rem_late_start_date=late("restart_date"), rem_late_end_date=late("reend_date"))


def table(name, rows):
    f = list(dict.fromkeys(k for r in rows for k in r))
    return [f"%T\t{name}", "%F\t" + "\t".join(f)] + ["%R\t" + "\t".join(str(r.get(k, "")) for k in f) for r in rows]


os.makedirs(OUT, exist_ok=True)
raw = os.path.join(tempfile.mkdtemp(), "raw.xer")
with open(raw, "w") as fh:
    fh.write("\n".join(["ERMHDR\t23.12"]
        + table("PROJECT", [{"proj_id": 1, "proj_short_name": "EXAMPLE-VILLAS", "clndr_id": 1, "last_recalc_date": s(DD), "plan_start_date": s(T0["A"]), "scd_end_date": s(finish)}])
        + table("CALENDAR", [{"clndr_id": 1, "clndr_name": "7 day week", "proj_id": 1, "day_hr_cnt": 8, "clndr_data": CAL}])
        + table("PROJWBS", [{"wbs_id": 10 + i, "proj_id": 1, "wbs_short_name": f"V{v}", "wbs_name": f"Villa {v}"} for i, v in enumerate("ABC")])
        + table("TASK", tasks)
        + table("TASKPRED", [{"task_pred_id": 500 + i, "task_id": a, "pred_task_id": b, "proj_id": 1, "pred_proj_id": 1, "pred_type": "PR_FS", "lag_hr_cnt": 0} for i, (a, b) in enumerate(links)])
        + ["%E"]) + "\n")
p6_layout.convert(raw, os.path.join(OUT, "last-update.xer"), sys.argv[1])

wb = openpyxl.Workbook()
ws = wb.active
for r in [["Activity ID", "Description", "% Complete", "Actual Start", "Actual Finish", "Days Left", "Comments"],
          ["VA-30", "Ground floor slab", 100, "26-May-2026", "03-Jun-2026", 0, ""],
          ["VA-40", "Blockwork", 100, "04-Jun-2026", "25-Jun-2026", 0, ""],
          ["VA-50", "Roof slab", 30, "26-Jun-2026", "", 10, "formwork up"],
          ["VB-20", "Foundations", 100, "30-May-2026", "14-Jul-2026", 0, ""],
          ["", "Blockwork", 20, "24-Jun-2026", "", 16, "gang of 4"]]:
    ws.append(r)
wb.save(os.path.join(OUT, "subcontractor-return.xlsx"))
with open(os.path.join(OUT, "site-report.txt"), "w", encoding="utf-8", newline="\n") as fh:
    fh.write("""EXAMPLE VILLAS - MONTHLY SITE REPORT, JUNE 2026 (made up for the skill's example)

Villa C: excavation started on 5 June 2026 and was completed on 14 June 2026.
Villa C: foundations started on 15 June 2026 and are 80% complete, with 4 days left.
Villa B: the ground floor slab is essentially complete.
Villa C: ground floor slab will start in July.
""")
print("example/ written")
