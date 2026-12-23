"""Whole tool on a resource-loaded schedule: report in, Hours sheet out, planner's figures back in, bad figures refused."""
import csv, json, os, sys, tempfile
from datetime import timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import openpyxl, update, verify, xer
src, out = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
S = xer.Schedule(src)
dd = S.data_date + timedelta(days=28)
live = [c for c, a in S.acts.items() if a["status"] == "TK_Active" and a["type"] == "TT_Task" and a["as"] and a["as"] < S.data_date]
soon = [c for c, a in S.acts.items() if a["status"] == "TK_NotStart" and a["type"] == "TT_Task" and a["es"] and S.data_date <= a["es"] < dd - timedelta(days=8)
        and all(S.acts[p]["af"] or p in live for p, *_ in a["preds"])]
os.makedirs(out, exist_ok=True)
rep = os.path.join(out, "report.csv")
f = lambda d: d.strftime("%d-%b-%Y")  # noqa: E731
with open(rep, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Activity ID", "Description", "Actual Start", "Actual Finish", "% Complete", "Remaining Duration (days)"])
    for i, c in enumerate(live[:20] + soon[:12]):
        a = S.acts[c]
        start = a["as"] or a["es"]
        if i % 2 == 0:
            w.writerow([c, a["name"], f(start), f(max(start, S.data_date) + timedelta(days=5)), 100, 0])
        else:
            left = max(1, round(min(a["rem_h"], a["orig_h"]) / a["hpd"] / 2))
            w.writerow([c, a["name"], f(start), "", max(0, round(100 * (1 - left * a["hpd"] / a["orig_h"]))), left])
r = update.run(src, dd, [rep], out)
need = [h for h in r["hours"] if h["need"]]
print(f"{os.path.basename(src)}: imported {len(r['applied'])}, assignments {len(r['hours'])}, asked {len(need)}, one file: {os.path.exists(os.path.join(out, 'import-into-p6.xer'))}")
print("   verify:", *(len(x) if not isinstance(x, int) else x for x in verify.verify(src, os.path.join(out, "import-into-p6.xer"), os.path.join(out, "result.json"))), "(activities, bad, touched)")
wb = openpyxl.load_workbook(os.path.join(out, "progress-update.xlsx"))
print("  ", *[(x[0].value, x[1].value) for x in wb["Read me"].iter_rows(max_col=2) if x[0].value and ("ssign" in str(x[0].value) or "units" in str(x[0].value) or "HOURS" in str(x[0].value))])
ws = wb["Hours"]
row = ws[3]
ans = os.path.join(out, "answers.xlsx")
row[11].value = float(row[7].value) + 12.5
wb.save(ans)
o2 = os.path.join(out, "with-answers")
r2 = update.run(src, dd, [rep], o2, answers=ans)
h = next(h for h in r2["hours"] if h["key"] == str(row[12].value))
assert h["basis"] == "planner" and abs(h["actual"] - row[11].value) < 0.01 and not h["need"], h
assert not verify.verify(src, os.path.join(o2, "import-into-p6.xer"), os.path.join(o2, "result.json"))[1]
for bad in ("about 40", -3, float(row[7].value) - 1 if row[7].value else "x"):
    row[11].value = bad
    wb.save(ans)
    try:
        update.run(src, dd, [rep], o2, answers=ans)
        print("   ACCEPTED A BAD ANSWER", bad)
    except SystemExit as e:
        print("   refused:", str(e)[:110])
