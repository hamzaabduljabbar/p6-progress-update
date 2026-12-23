"""Real contractor's report (St Mary's College roof, October 2023), read by read_text.py. The P6 schedule is handmade, theirs isn't public."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from datetime import datetime
import claims, read_text, update
O = "out/stmarys"
os.makedirs(O, exist_ok=True)
STEPS = [("Site Set Up", ["External Site Hoarding"]), ("Scaffolding", ["Scaffolding Design Approval", "External Scaffolding"])] + [
    (f"Roof {n}", ["Remove Existing Slate Roof Coverings", "New Insulation", "New Tapco Slate Roof Coverings and Ridges"]) for n in (1, 3, 5)] + [("Roof 2", ["Remove Existing Lantern and Infill"])]
L = ["ERMHDR\t23.12", "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date\tclndr_id", "%R\t1\tJ711\t2023-09-18 00:00\t1", "%T\tCALENDAR", "%F\tclndr_id\tday_hr_cnt\tclndr_data", "%R\t1\t8\t",
     "%T\tPROJWBS", "%F\twbs_id\tproj_id\twbs_name\tparent_wbs_id"] + [f"%R\t{50 + i}\t1\t{a}\t" for i, (a, _) in enumerate(STEPS)]
L += ["%T\tTASK", "%F\ttask_id\tproj_id\twbs_id\tclndr_id\tphys_complete_pct\tcomplete_pct_type\ttask_type\tstatus_code\ttask_code\ttask_name\ttotal_float_hr_cnt\tremain_drtn_hr_cnt\ttarget_drtn_hr_cnt\tact_start_date\tact_end_date\tearly_start_date\texpect_end_date"]
k = 0
for i, (_, names) in enumerate(STEPS):
    for n in names:
        k += 1
        L.append(f"%R\t{900 + k}\t1\t{50 + i}\t1\t0\tCP_Phys\tTT_Task\tTK_NotStart\tJ{k:02d}0\t{n}\t0\t40\t40\t\t\t2023-09-{18 + k % 10} 08:00\t")
open(f"{O}/sept.xer", "w").write("\n".join(L + ["%E"]) + "\n")
txt = read_text.write("tests/real/stmarys/report.pdf", O)
C = [("p2 l5", "External Site Hoarding and Segregation Erected", "External Site Hoarding", "Site Set Up", "done"), ("p2 l12", "Scaffolding Design Reviewed and Approved by PC TWC (LC)", "Scaffolding Design Approval", "Scaffolding", "done"),
     ("p2 l13", "External Scaffolding Erected in Line with Scaffolding Design", "External Scaffolding", "Scaffolding", "done"), ("p2 l27", "Existing Lantern Removed and Infilled", "Remove Existing Lantern and Infill", "Roof 2", "done")]
for r, at in (("Roof 1", (18, 19, 22)), ("Roof 5", (33, 34, 37))):
    C += [(f"p2 l{at[0]}", "Existing Slate Roof Coverings Removed and Disposed from Site", "Remove Existing Slate Roof Coverings", r, "done"), (f"p2 l{at[1]}", "New Insulation Installed", "New Insulation", r, "done"),
          (f"p2 l{at[2]}", "New Tapco Slate Roof Coverings and Ridges Installed and Complete", "New Tapco Slate Roof Coverings and Ridges", r, "done")]
C += [("p3 l28", "New Tapco Slate Roof Coverings and Ridges Installed and Complete", "New Tapco Slate Roof Coverings and Ridges", "Roof 3", "planned")]
with open(f"{O}/report-claims.csv", "w", encoding="utf-8", newline="") as fh:
    csv.writer(fh).writerows([claims.COLS] + [[r, q, w, a, "", kind, "", "", "", ""] for r, q, w, a, kind in C])
rows, bad, planned, _ = claims.check(txt, f"{O}/report-claims.csv")
assert not bad and len(rows) == 10 and planned == 1, (bad, len(rows), planned)
with open(f"{O}/report-checked.csv", "w", encoding="utf-8", newline="") as fh:
    csv.writer(fh).writerows([claims.OUT] + rows)
r = update.run(f"{O}/sept.xer", datetime(2023, 10, 27), [f"{O}/report-checked.csv"], O + "/run")
print("imported", sorted(r["applied"]), "| questions", len(r["questions"]))
for q in r["questions"]:
    print("  ", q["code"], q["question"][:150])
