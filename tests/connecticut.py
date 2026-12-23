"""Real written reports (Bridgeport Harbor 5, June and July 2017). The reports are real; the P6 schedule is handmade, theirs isn't public."""
import os, shutil, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from datetime import datetime
import claims, csv, p6_update_xer, update, xer
ACT = [("C1010", "Remove Subsurface Obstructions", "Site Work", 40), ("C1020", "Sheet Pile Wall", "Site Work", 30), ("C1030", "Import & Place Site Fill", "Site Work", 120),
       ("C1040", "Install Rigid Inclusions", "Foundations", 60), ("C1050", "Install Steel Pipe Piles", "Foundations", 60), ("C1060", "Piles - CTG Foundation", "Foundations", 15),
       ("C1070", "Piles - GIS Building", "Foundations", 15), ("C1080", "Piles - STG Foundation", "Foundations", 15), ("C1090", "Soil Erosion & Sediment Control", "Site Work", 20),
       ("C1100", "Stormwater Infiltration Trench", "Site Work", 15), ("C1110", "Orange Geotextile Warning Fabric", "Remediation", 90), ("C1120", "Underground Utilities", "Site Work", 100),
       ("C1130", "Stormwater Conveyance System", "Site Work", 60), ("C1140", "Cultural Resource Review Update Approval", "Permits", 30), ("C1150", "Roll-Off Unloading Permit Application", "Permits", 20),
       ("C1160", "HRSG Delivery", "Deliveries", 5), ("C1170", "Barge Fill Deliveries", "Deliveries", 60), ("C1180", "HRSG Foundation", "Foundations", 45)]


def build(path):
    out = ["ERMHDR\t23.12", "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date\tclndr_id", "%R\t1\tBHS5\t2017-05-31 00:00\t1", "%T\tCALENDAR", "%F\tclndr_id\tday_hr_cnt\tclndr_data", "%R\t1\t8\t",
           "%T\tPROJWBS", "%F\twbs_id\tproj_id\twbs_name\tparent_wbs_id"]
    w = {a: 50 + i for i, a in enumerate(dict.fromkeys(x[2] for x in ACT))}
    out += [f"%R\t{i}\t1\t{a}\t" for a, i in w.items()]
    out += ["%T\tTASK", "%F\ttask_id\tproj_id\twbs_id\tclndr_id\tphys_complete_pct\tcomplete_pct_type\ttask_type\tstatus_code\ttask_code\ttask_name\ttotal_float_hr_cnt\tremain_drtn_hr_cnt\ttarget_drtn_hr_cnt\tact_start_date\tact_end_date\tearly_start_date\texpect_end_date"]
    for i, (c, n, a, d) in enumerate(ACT):  # work the May report has under way is started; the rest is not
        on = c in ("C1010", "C1020", "C1030", "C1040", "C1090", "C1110", "C1140", "C1150", "C1050")
        out.append("\t".join(map(str, ["%R", 900 + i, 1, w[a], 1, 10 if on else 0, "CP_Phys", "TT_Task", "TK_Active" if on else "TK_NotStart", c, n, 80, d * 8, d * 8,
                                       "2017-05-01 08:00" if on else "", "", "2017-06-01 08:00" if on else "2017-07-10 08:00", ""])))
    open(path, "w").write("\n".join(out + ["%E"]) + "\n")


def checked(m):
    rows, bad, planned, missed = claims.check(f"out/ct/2017-{m}.txt", f"out/ct/2017-{m}-claims.csv")
    assert not bad, bad
    p = f"out/ct/2017-{m}-checked.csv"
    with open(p, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([claims.OUT] + rows)
    return p


build("out/ct/may.xer")
prev = "out/ct/may.xer"
for m, dd in (("06", "2017-06-29"), ("07", "2017-07-31")):
    r = update.run(prev, datetime.strptime(dd, "%Y-%m-%d"), [checked(m)], f"out/ct/run-{m}")
    print("==", m, "imported:", {c: (n["status"][3:], f"{n['pct']:g}%", str(n["af"])[:10]) for c, n in r["applied"].items()})
    for e in r["exceptions"]:
        if e["severity"] != "INFO":
            print("  ", e["severity"], e["code"], e["check"], e["message"][:110])
    for q in r["questions"]:
        print("   ?", q["impact"], q["code"], q["question"][:215])
    prev = f"out/ct/run-{m}/import-into-p6.xer"
