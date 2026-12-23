"""One file back into P6: the planner's own XER with this period's status written in.

Only the applied activities' status fields, their resource units and costs, and the project's data date change. Every other byte is the planner's export.
The fields match what P6 25 itself writes when progress is recorded (checked on two projects).
"""
import p6_xlsx

CLEARED = ("total_float_hr_cnt", "restart_date", "reend_date", "rem_late_start_date", "rem_late_end_date")  # P6 blanks these on finished work


class CannotWrite(Exception):
    """The one-file route isn't safe for this schedule; the caller falls back to the Excel files."""


def stamp(d):
    return d.strftime("%Y-%m-%d %H:%M") if d else ""


def number(v, places=6):
    s = f"{v:.{places}f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def assignment(row, col, h, task):
    """One resource assignment's new units, costs and dates, given its hours.plan row and the activity's new dates."""
    get = lambda f: float(row[col[f]] or 0) if f in col else 0.0  # noqa: E731
    new = {"act_reg_qty": number(h["actual"]), "remain_qty": number(h["remaining"]),
           "act_reg_cost": number(h["act_cost"], 4), "remain_cost": number(h["rem_cost"], 4),
           "act_start_date": row[col["act_start_date"]]}
    if new["act_start_date"] in ("", task["old_start"]):  # moves with the activity unless the resource started on its own date
        new["act_start_date"] = task["act_start_date"]
    if "act_this_per_qty" in col:
        new["act_this_per_qty"] = number(get("act_this_per_qty") + h["actual"] - get("act_reg_qty"))
        new["act_this_per_cost"] = number(get("act_this_per_cost") + h["act_cost"] - get("act_reg_cost"), 4)
    if h["finished"]:
        new.update({"act_end_date": row[col["act_end_date"]] or task["act_end_date"], "remain_qty_per_hr": "0", "relag_drtn_hr_cnt": "0",
                    **{f: "" for f in ("restart_date", "reend_date", "rem_late_start_date", "rem_late_end_date")}})
    elif h["rem_h"]:
        new["remain_qty_per_hr"] = number(h["remaining"] / h["rem_h"], 8)
    return {f: v for f, v in new.items() if f in col}


def write(src, dst, sch, dd, applied, hrs=()):
    raw = open(src, "rb").read()
    lines = raw.decode("latin-1").split("\n")  # latin-1 keeps every byte as it is
    ids = {sch.acts[c]["id"]: c for c in applied}
    table, col, done, projects = None, {}, 0, 0
    by_key, by_code, dates, rs_lines, rs_col = {h["key"]: h for h in hrs}, {}, {}, [], {}
    for h in hrs:
        by_code.setdefault(h["code"], []).append(h)
    for i, line in enumerate(lines):
        end = "\r" if line.endswith("\r") else ""
        parts = line.rstrip("\r").split("\t")
        if parts[0] == "%T":
            table = parts[1].strip()
        elif parts[0] == "%F":
            col = {f.strip(): k for k, f in enumerate(parts)}
        elif parts[0] == "%R" and table == "PROJECT":
            projects += 1
            if projects > 1:
                raise CannotWrite("the XER holds more than one project; export only the one you're updating")
            row = parts + [""] * (len(col) + 1 - len(parts))
            row[col["last_recalc_date"]] = stamp(dd)
            lines[i] = "\t".join(row) + end
        elif parts[0] == "%R" and table == "TASKRSRC":
            if parts[col["task_id"]] in ids:
                if parts[col["taskrsrc_id"]] not in by_key:
                    raise CannotWrite("a resource assignment on an updated activity has no units worked out")
                rs_col = col
                rs_lines.append(i)  # written last: they take the activity's new dates
        elif parts[0] == "%R" and table == "TASK" and parts[col["task_id"]] in ids:
            c = ids[parts[col["task_id"]]]
            n, a = applied[c], sch.acts[c]
            t0, t1 = p6_xlsx.day_times(sch.cal_data.get(a["cal"], ""))
            new = {"status_code": n["status"], "act_start_date": stamp(p6_xlsx.at(n["as"], t0)), "act_end_date": stamp(p6_xlsx.at(n["af"], t1))}
            if n["as"] and a["as"] and n["as"].date() == a["as"].date():
                new.pop("act_start_date")  # already recorded: keep P6's own time of day
            if n["af"]:
                new.update({"phys_complete_pct": "100", "remain_drtn_hr_cnt": "0", **{f: "" for f in CLEARED if f in col}})
            else:
                if a["pct_type"] != "CP_Drtn":  # P6 works a Duration % out from remaining duration
                    new["phys_complete_pct"] = f"{n['pct']:g}"
                if n["rem_h"] is not None:
                    new["remain_drtn_hr_cnt"] = number(n["rem_h"], 4)
                if n["ef"]:
                    new["expect_end_date"] = stamp(p6_xlsx.at(n["ef"], t1))
            # the activity's own labour and equipment totals move by what its assignments moved
            for kind, word in (("RT_Labor", "work"), ("RT_Equip", "equip")):
                hs = [h for h in by_code.get(c, ()) if h["kind"] == kind]
                if hs:
                    get = lambda f: float(parts[col[f]] or 0)  # noqa: E731
                    d = sum(h["actual"] - h["last_actual"] for h in hs)
                    new[f"act_{word}_qty"] = number(get(f"act_{word}_qty") + d)
                    new[f"remain_{word}_qty"] = number(sum(h["remaining"] for h in hs))
                    if f"act_this_per_{word}_qty" in col:
                        new[f"act_this_per_{word}_qty"] = number(get(f"act_this_per_{word}_qty") + d)
            missing = [f for f in new if f not in col]
            if missing:
                raise CannotWrite(f"the XER has no {', '.join(missing)} column")
            row = parts + [""] * (len(col) + 1 - len(parts))
            for f, v in new.items():
                row[col[f]] = v
            lines[i] = "\t".join(row) + end
            dates[parts[col["task_id"]]] = {"old_start": parts[col["act_start_date"]], **{f: row[col[f]] for f in ("act_start_date", "act_end_date")}}
            done += 1
    if done != len(applied):
        raise CannotWrite(f"found {done} of {len(applied)} activities in the XER")
    want = sum(not k.startswith("task:") for k in by_key)  # task: units held on the activity itself, no row of their own
    if len(rs_lines) != want:
        raise CannotWrite(f"found {len(rs_lines)} of {want} resource assignments in the XER")
    for i in rs_lines:
        end = "\r" if lines[i].endswith("\r") else ""
        row = lines[i].rstrip("\r").split("\t")
        row += [""] * (len(rs_col) + 1 - len(row))
        for f, v in assignment(row, rs_col, by_key[row[rs_col["taskrsrc_id"]]], dates[row[rs_col["task_id"]]]).items():
            row[rs_col[f]] = v
        lines[i] = "\t".join(row) + end
    with open(dst, "wb") as fh:
        fh.write("\n".join(lines).encode("latin-1"))
    return done
