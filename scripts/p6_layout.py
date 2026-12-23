"""Rewrite a cut-down XER into the full table layout of a real P6 23.12 export, so P6 can import it.
Schedule data is copied unchanged; only missing tables, columns and the root WBS node are added.

  py scripts/p6_layout.py in.xer out.xer <xer_template.json>
"""
import base64
import json
import sys
import uuid

import xer


def guid():
    return base64.b64encode(uuid.uuid4().bytes).decode()[:22].replace("+", "-").replace("/", "_")


def convert(src, dst, template):
    tm, t = json.load(open(template, encoding="utf-8")), xer.read(src)
    p = t["PROJECT"][0]
    pid, short, dd = p["proj_id"], p["proj_short_name"], p["last_recalc_date"]
    out = ["\t".join(["ERMHDR", "23.12", dd[:10], "Project", "ADMIN", "admin", "dbxDatabaseNoName", "Project Management", "USD"])]

    def table(name, rows, default=True):
        out.append("%T\t" + name)
        out.append("%F\t" + "\t".join(tm[name]["fields"]))
        for r in rows:
            base = {**(tm[name].get("default", {}) if default else {}), **r}
            out.append("%R\t" + "\t".join(str(base.get(f, "")) for f in tm[name]["fields"]))

    usd = next(r for r in tm["CURRTYPE"]["rows"] if r["curr_short_name"] == "USD")
    table("CURRTYPE", [{**usd, "curr_id": 1, "base_exch_rate": 1}], False)
    table("OBS", tm["OBS"]["rows"], False)
    obs = tm["OBS"]["rows"][0]["obs_id"]
    blank = dict.fromkeys(["plan_end_date", "fcst_start_date", "last_checksum", "task_code_prefix", "sum_base_proj_id", "source_proj_id",
                           "orig_proj_id", "acct_id", "base_type_id", "fintmpl_id", "location_id", "last_fin_dates_id"], "")
    table("PROJECT", [{**blank, **p, "add_date": dd, "last_schedule_date": dd, "guid": guid(), "add_by_name": "ADMIN"}])
    cal = []
    for c in t["CALENDAR"]:
        days = c["clndr_data"].count("(0||0(s|")
        h = float(c["day_hr_cnt"])
        cal.append({**c, "default_flag": "N", "clndr_type": "CA_Project", "base_clndr_id": "", "last_chng_date": dd,
                    "week_hr_cnt": round(h * days), "month_hr_cnt": round(h * days * 4.3), "year_hr_cnt": round(h * days * 52), "rsrc_private": "N"})
    table("CALENDAR", cal)
    common = {"proj_id": pid, "obs_id": obs, "status_code": "WS_Open"}
    root = "90000"
    wbs = [{**common, "wbs_id": root, "seq_num": 0, "proj_node_flag": "Y", "wbs_short_name": short, "wbs_name": short, "parent_wbs_id": "", "guid": guid()}]
    for i, w in enumerate(t["PROJWBS"], 1):
        wbs.append({**common, **w, "seq_num": i, "proj_node_flag": "N", "parent_wbs_id": root, "guid": guid()})
    table("PROJWBS", wbs)
    table("TASK", [{"duration_type": "DT_FixedDUR2", "free_float_hr_cnt": "", **a, "guid": guid(), "create_date": dd, "update_date": dd,
                    "create_user": "ADMIN", "update_user": "ADMIN"} for a in t["TASK"]])
    table("TASKPRED", [{"comments": "", "float_path": "", "aref": "", "arls": "", **l} for l in t["TASKPRED"]])
    with open(dst, "w", encoding="cp1252", errors="replace", newline="") as fh:
        fh.write("\r\n".join(out + ["%E"]) + "\r\n")


if __name__ == "__main__":
    convert(*sys.argv[1:4])
