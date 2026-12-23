"""Minimal XER reader: tables -> list of dict rows. Reads only what the progress update needs."""
from datetime import datetime


def read(path):
    tables, cur, fields = {}, None, []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if line.startswith("%T"):
                cur = line.split("\t", 1)[1].strip()
                tables[cur] = []
            elif line.startswith("%F") and cur:
                fields = line.split("\t")[1:]
            elif line.startswith("%R") and cur:
                vals = line.split("\t")[1:]
                tables[cur].append(dict(zip(fields, vals + [""] * (len(fields) - len(vals)))))
    return tables


def dt(s):
    s = (s or "").strip()
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    return None


def num(s, default=None):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


class Schedule:
    """One XER update: activities by code, predecessors, WBS names, hours/day, data date."""

    def __init__(self, path):
        t = read(path)
        self.path = path
        proj = t.get("PROJECT", [{}])[0]
        self.name = proj.get("proj_short_name", "")
        self.data_date = dt(proj.get("last_recalc_date"))
        self.act_pct_link = proj.get("act_pct_link_flag") == "Y"
        self.rsrc, self.expenses = t.get("TASKRSRC", []), t.get("PROJCOST", [])
        self.rsrc_name = {r["rsrc_id"]: r.get("rsrc_name") or r.get("rsrc_short_name", "") for r in t.get("RSRC", [])}
        self.hpd = {c["clndr_id"]: num(c.get("day_hr_cnt"), 8.0) or 8.0 for c in t.get("CALENDAR", [])}
        self.cal_data = {c["clndr_id"]: c.get("clndr_data", "") for c in t.get("CALENDAR", [])}
        self.wbs = {w["wbs_id"]: w.get("wbs_name") or w.get("wbs_short_name", "") for w in t.get("PROJWBS", [])}
        up = {w["wbs_id"]: w.get("parent_wbs_id") for w in t.get("PROJWBS", [])}

        def path(i):
            """WBS names from the activity's own level up to the project."""
            o = []
            while i in self.wbs and len(o) < 30:
                o.append(self.wbs[i])
                i = up.get(i)
            return o
        self.acts, by_id = {}, {}
        for r in t.get("TASK", []):
            a = {
                "id": r["task_id"], "code": r.get("task_code", ""), "name": r.get("task_name", ""),
                "wbs": self.wbs.get(r.get("wbs_id"), ""), "path": path(r.get("wbs_id")), "type": r.get("task_type", ""),
                "status": r.get("status_code", ""), "pct_type": r.get("complete_pct_type", ""), "dur_type": r.get("duration_type", ""),
                "pct": num(r.get("phys_complete_pct"), 0.0), "rem_h": num(r.get("remain_drtn_hr_cnt"), 0.0),
                "orig_h": num(r.get("target_drtn_hr_cnt"), 0.0),
                "as": dt(r.get("act_start_date")), "af": dt(r.get("act_end_date")),
                "es": dt(r.get("early_start_date")) or dt(r.get("restart_date")),
                "ef": dt(r.get("early_end_date")) or dt(r.get("reend_date")),
                "cal": r.get("clndr_id"), "tf_h": num(r.get("total_float_hr_cnt")), "hpd": self.hpd.get(r.get("clndr_id"), 8.0), "preds": [],
                "units": {k: r.get(k, "") for k in ("target_work_qty", "act_work_qty", "remain_work_qty", "target_equip_qty", "act_equip_qty", "remain_equip_qty")},
            }
            self.acts[a["code"]] = a
            by_id[a["id"]] = a
        for p in t.get("TASKPRED", []):
            s, q = by_id.get(p.get("task_id")), by_id.get(p.get("pred_task_id"))
            if s and q:
                s["preds"].append((q["code"], p.get("pred_type", "PR_FS"), num(p.get("lag_hr_cnt"), 0.0)))
