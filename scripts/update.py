"""Progress reports + last P6 update -> reviewed status, P6 import workbook, exceptions, questions, change log.

  py -I scripts/update.py --xer last.xer --data-date 2013-04-19 --reports a.xlsx b.csv --out out/job

Rules: activity ID first, then name/area match with a confidence. Weak matches and lines with errors are NEVER put
in the import: they go to the exceptions/questions for the planner. Forecast dates are NOT calculated here; the
planner imports the status and runs Tools > Schedule in P6, so P6's own scheduling options decide the dates.
"""
import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime, timedelta
from difflib import SequenceMatcher

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dashboard  # noqa: E402
import hours  # noqa: E402
import p6_update_xer  # noqa: E402
import p6_xlsx  # noqa: E402
import questions  # noqa: E402
import xer  # noqa: E402

# ---------------------------------------------------------------- report reading
HEAD = {
    "code": ["activity id", "act id", "id", "task code", "activity code", "p6 id", "code"],
    "name": ["activity", "activity name", "description", "task", "item", "work item", "scope", "name"],
    "area": ["area", "location", "zone", "wbs", "level", "floor"],
    "status": ["status", "state"],
    "pct": ["% complete", "percent complete", "%", "pct", "progress", "% done", "complete %"],
    "as": ["actual start", "started", "start date", "date started", "act start"],
    "af": ["actual finish", "finished", "completed", "finish date", "date completed", "act finish"],
    "rem": ["remaining days", "remaining duration", "days left", "remaining", "rem dur"],
    "ef": ["expected finish", "forecast finish", "will finish", "est finish"],
    "note": ["comments", "comment", "notes", "remarks", "note"],
    "unclear": ["unclear"],
    "quote": ["quote"],
    "ref": ["ref"],
    "rdate": ["report date", "as of", "week ending", "date"],
}


def norm_head(h):
    return re.sub(r"\s+", " ", str(h or "").strip().lower().replace("_", " "))


def map_headers(headers):
    out, used = {}, set()
    # exact synonyms first, then contains
    for key, syns in HEAD.items():
        for i, h in enumerate(headers):
            if i not in used and norm_head(h) in syns:
                out[key] = i
                used.add(i)
                break
    for key, syns in HEAD.items():
        if key in out:
            continue
        for i, h in enumerate(headers):
            if i not in used and any(s in norm_head(h) for s in syns if len(s) > 3):
                out[key] = i
                used.add(i)
                break
    return out


def read_rows(path):
    """-> column map, data rows, reference of each row (its line number, or page and line in a PDF), notes about the file"""
    if path.lower().endswith(".pdf"):
        import read_pdf
        try:
            heads, rows, info = read_pdf.table(path)
        except read_pdf.Unreadable as e:
            raise SystemExit(f"{path}: {e}. Read it as a written report instead (see SKILL.md, claims file).")
        notes = info["notes"] + ([f"data date printed on it: {info['data_date']}"] if info["data_date"] else [])
        return map_headers(heads), rows, [r[-1] for r in rows], {"notes": notes, "data_date": info["data_date"]}
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    else:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    # header = first row with >=2 recognised columns
    for i, r in enumerate(rows[:15]):
        m = map_headers(r)
        if ("code" in m or "name" in m) and len(m) >= 2:
            keep = [(n, x) for n, x in enumerate(rows[i + 1:], i + 2) if any(str(v or "").strip() for v in x)]
            return m, [x for _, x in keep], [n for n, _ in keep], {"notes": [], "data_date": None}
    raise SystemExit(f"{path}: no header row with an activity ID or name column")


MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def pdate(v, dayfirst=True):
    if v is None or str(v).strip() == "":
        return None, None
    if isinstance(v, datetime):
        return v, None
    s = str(v).strip()
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f), None
        except ValueError:
            pass
    m = re.match(r"(\d{1,2})[-\s]([A-Za-z]{3})[a-z]*[-\s](\d{2,4})$", s)
    if m and m.group(2).lower() in MON:
        y = int(m.group(3))
        return datetime(y + 2000 if y < 100 else y, MON[m.group(2).lower()], int(m.group(1))), None
    m = re.match(r"([A-Za-z]{3})[a-z]*[-\s](\d{1,2}),?[-\s](\d{2,4})$", s)  # Mar-27-24, March 27, 2024
    if m and m.group(1).lower() in MON:
        y = int(m.group(3))
        return datetime(y + 2000 if y < 100 else y, MON[m.group(1).lower()], int(m.group(2))), None
    m = re.match(r"(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})$", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        d, mo = (a, b) if dayfirst else (b, a)
        warn = "day/month order assumed" if a <= 12 and b <= 12 and a != b else None
        try:
            return datetime(y, mo, d), warn
        except ValueError:
            return None, f"bad date '{s}'"
    return None, f"unreadable date '{s}'"


def pnum(v, frac=False):
    if v is None or str(v).strip() == "":
        return None
    s = str(v).strip().replace("%", "").replace(",", ".")
    try:
        x = float(s)
    except ValueError:
        return None
    return x * 100 if frac and 0 < x <= 1 and "." in s and isinstance(v, float) else x


def infer_dayfirst(m, rows, default):
    a_big = b_big = False
    for r in rows:
        for key in ("as", "af", "ef"):
            if key in m and m[key] < len(r):
                x = re.match(r"(\d{1,2})[/.](\d{1,2})[/.]\d{2,4}$", str(r[m[key]] or "").strip())
                if x:
                    a_big |= int(x.group(1)) > 12
                    b_big |= int(x.group(2)) > 12
    if a_big and not b_big:
        return True, True
    if b_big and not a_big:
        return False, True
    return default, False


def read_report(path, dayfirst):
    m, rows, refs, info = read_rows(path)
    dayfirst, sure = infer_dayfirst(m, rows, dayfirst)
    src = os.path.splitext(os.path.basename(path))[0]
    lines = []
    for k, r in enumerate(rows):
        get = lambda key: r[m[key]] if key in m and m[key] < len(r) else None  # noqa: E731
        ln = {"src": src, "row": (str(r[m["ref"]] or "").strip() if "ref" in m and "quote" in m else "") or refs[k], "code": str(get("code") or "").strip(), "name": str(get("name") or "").strip(),
              "area": str(get("area") or "").strip(), "status": str(get("status") or "").strip().lower(),
              "note": str(get("note") or "").strip(), "warn": [], "unread": {},
              "quote": str(get("quote") or "").strip(), "unclear": str(get("unclear") or "").strip()}
        for key in ("as", "af", "ef", "rdate"):
            d, w = pdate(get(key), dayfirst)
            ln[key] = d
            if w and d is None and key != "rdate":
                ln["unread"][key] = str(get(key)).strip()
            elif w and not (sure and w == "day/month order assumed"):
                ln["warn"].append(f"{key}: {w}")
        ln["pct"], ln["rem"] = pnum(get("pct"), frac=True), pnum(get("rem"))
        if ln["status"] in ("complete", "completed", "done", "finished") and ln["pct"] is None:
            ln["pct"] = 100.0
        if ln["code"] or ln["name"]:
            lines.append(ln)
    return lines, sorted(m), info


# ---------------------------------------------------------------- matching
ABBR = {"temp": "temporary", "inst": "installation", "install": "installation", "fdn": "foundation", "fdns": "foundations",
        "conc": "concrete", "elec": "electrical", "mech": "mechanical", "struct": "structure", "ext": "external",
        "int": "internal", "lvl": "level", "flr": "floor", "rf": "roof", "blk": "block", "excav": "excavation"}


def norm(s):
    toks = re.findall(r"[a-z0-9]+", str(s).lower())
    return " ".join(ABBR.get(t, t) for t in toks)


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    seq = SequenceMatcher(None, a, b).ratio()
    ta, tb = set(a.split()), set(b.split())
    jac = len(ta & tb) / len(ta | tb)
    srt = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    s = max(seq, srt, jac)
    na, nb = {t for t in ta if t.isdigit()}, {t for t in tb if t.isdigit()}
    if na != nb:  # "stross 3" is never "stross 4"
        s -= 0.5
    return s


NOTHING = "in progress last update, nothing reported. What's its status?"
MANY = 3  # a no-ID line that fits more activities than this can't contradict a report by ID or by name + area


def area_score(area, a):
    """Site reports name the villa, floor or zone, which can sit at any WBS level above the activity."""
    if not a["wbs"]:
        return 0
    if norm(area) == norm(a["wbs"]):
        return 0.15
    want = set(area.lower().split())
    for level in a["path"][1:]:
        if norm(area) == norm(level) or (len(want) > 1 and want <= set(level.lower().split())):
            return 0.15
    return -0.1


def match(ln, sch, codes_ci):
    if ln["code"]:
        c = codes_ci.get(ln["code"].lower())
        if c:
            return c, "HIGH", "activity ID"
        if not ln["name"]:
            return None, "NONE", f"ID '{ln['code']}' not in schedule"
    scored = []
    for a in sch.acts.values():
        s = sim(ln["name"], a["name"])
        if ln["area"]:
            s += area_score(ln["area"], a)
        scored.append((s, a["code"]))
    scored.sort(reverse=True)
    if not scored:
        return None, "NONE", "empty schedule"
    best, code = scored[0]
    second = scored[1][0] if len(scored) > 1 else 0
    why = f"name {best:.2f}, next {second:.2f}"
    if best >= 0.9 and best - second >= 0.08:
        return code, "MEDIUM", why
    if best >= 0.6:
        ln["_ties"] = [c for v, c in scored if v >= best - 0.08]
        return code, "LOW", why + (" (ambiguous)" if best - second < 0.08 else "")
    return None, "NONE", why


# ---------------------------------------------------------------- core
def same_start(raw, known):
    """A cut-off date ('21-Aug-2') is only acceptable as a repeat of a date P6 already holds."""
    if not known:
        return False
    raw = raw.replace("[cut off]", "").lower()
    return len(raw) >= 6 and any(known.strftime(f).lower().startswith(raw) for f in ("%d-%b-%y", "%d-%b-%Y", "%b-%d-%y", "%b-%d-%Y"))


def wdays(a, b):
    """Working days Mon-Fri from date a to date b (rough, for suggestions only)."""
    if not a or not b or b <= a:
        return 0
    n, d = 0, a.date()
    while d < b.date():
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def fmt(d):
    return d.strftime("%Y-%m-%d") if d else ""


def run(xer_path, data_date, reports, out, dayfirst=True, units="day", answers=None):
    sch = xer.Schedule(xer_path)
    dd = data_date
    codes_ci = {c.lower(): c for c in sch.acts}
    exc, matches, headers = [], [], {}
    ask = {}  # one question per report line ("line:source:row") or activity ("act:code")
    if answers and str(answers).lower().endswith(".json"):
        dashboard.check_answers(answers, sch, dd)
    ans = questions.read_answers(answers, lambda v: pdate(v, dayfirst)[0], lambda v: pnum(v, frac=True), pnum) if answers else {}
    for k, v in ans.items():
        if v["id"] and v["id"].lower() not in codes_ci:
            raise SystemExit(f"Answer for {k}: activity '{v['id']}' isn't in the schedule")

    def question(key, code, text, cands=()):
        if ans.get(key, {}).get("none"):
            return
        q = ask.setdefault(key, {"key": key, "code": code, "question": [], "cands": list(cands)})
        if text not in q["question"]:
            q["question"].append(text)

    def flag(code, check, sev, msg, src=""):
        exc.append({"code": code, "check": check, "severity": sev, "message": msg, "source": src})

    claims = {}
    for rp in reports:
        lines, hdr, info = read_report(rp, dayfirst)
        headers[os.path.basename(rp)] = hdr
        for n in info["notes"]:
            flag("", "report note", "INFO", n, os.path.basename(rp))
        printed = pdate(info["data_date"], dayfirst)[0] if info["data_date"] else None
        if printed and printed.date() != dd.date():
            flag("", "report data date", "WARN", f"the report's data date is {fmt(printed)}, this update uses {fmt(dd)}", os.path.basename(rp))
        coded = [ln["code"].lower() for ln in lines if ln["code"]]
        own_ids = len(coded) >= 3 and sum(c in codes_ci for c in coded) >= len(coded) / 2  # this report uses the schedule's IDs
        for ln in lines:
            lkey = f"line:{ln['src']}:{ln['row']}"
            given = ans.get(lkey)
            if given and given["none"]:
                matches.append({"source": ln["src"], "row": ln["row"], "reported": ln["code"] or ln["name"], "area": ln["area"], "matched": "",
                                "name": "", "confidence": "IGNORED", "why": "planner: nothing to record", "_line": ln})
                continue
            if given:
                code, conf, why = codes_ci[given["id"].lower()], "HIGH", "planner's answer"
                for f in ("as", "af", "pct", "rem"):
                    ln[f] = given[f] if given[f] is not None else ln[f]
            else:
                code, conf, why = match(ln, sch, codes_ci)
                if own_ids and ln["code"] and conf != "HIGH":
                    # an ID this schedule doesn't have, in a report that otherwise uses its IDs: added or renumbered, not a typo to match by name
                    ln["_ties"] = []
                    if not (ln["as"] or ln["af"] or ln["pct"]):
                        flag(ln["code"], "not in the schedule", "INFO", f"'{ln['name']}' is in the report but not in the P6 file; no progress on it yet", f"{ln['src']} {ln['row']}")
                        matches.append({"source": ln["src"], "row": ln["row"], "reported": ln["code"], "area": ln["area"], "matched": "", "name": "",
                                        "confidence": "NEW", "why": "ID not in the schedule", "_line": ln})
                        continue
                    code, conf, why = None, "NEW", "ID not in the schedule"
            matches.append({"source": ln["src"], "row": ln["row"], "reported": ln["code"] or ln["name"], "area": ln["area"],
                            "matched": code or "", "name": sch.acts[code]["name"] if code else "", "confidence": conf, "why": why,
                            "_line": ln})
            if ln["unclear"] and why != "planner's answer":
                conf, why = "UNCLEAR", ln["unclear"]  # written wording that isn't a status: ask, never import
            for w in ln["warn"]:
                flag(code or ln["name"], "date format", "WARN", w, f"{ln['src']} row {ln['row']}")
            if conf in ("HIGH", "MEDIUM"):
                claims.setdefault(code, []).append(ln)
            else:
                ties = ln.get("_ties") or ([code] if code else [])
                if conf == "UNCLEAR":
                    question(lkey, code or "", f"The report says \"{ln['quote']}\" ({ln['src']} {ln['row']}): {why}. "
                             + ("What's the status?" if len(ties) == 1 else "Which activity, and what's its status?"), ties)
                    continue
                said = ", ".join(x for x in (f"started {fmt(ln['as'])}" if ln["as"] else "", f"finished {fmt(ln['af'])}" if ln["af"] else "",
                                             f"{ln['pct']:g}%" if ln["pct"] is not None else "") if x)
                where = f"{ln['src']} row {ln['row']}"
                question(lkey, code or "", f"'{ln['name'] or ln['code']}' ({where}{'; ' + said if said else ''}): "
                         + (f"ID {ln['code']} isn't in the P6 file but has progress. Add the activity in P6, or give the ID it replaces."
                            if conf == "NEW" else f"is this {code} '{sch.acts[code]['name']}'?" if len(ties) == 1 else
                            "which one is it?" if ties else "which activity is this? Nothing matches."), ties)

    # the planner's word on an activity overrides the reports for the fields they filled in
    said_by_planner = {}
    for k, v in ans.items():
        if k.startswith("act:") and not v["none"]:
            code = codes_ci.get((v["id"] or k[4:]).lower())
            if not code:
                raise SystemExit(f"Answer for {k}: that activity isn't in the schedule")
            said_by_planner[code] = v
            claims.setdefault(code, [])

    applied, blocked, idle = {}, set(), set()
    for code, lns in claims.items():
        a = sch.acts[code]
        merged, srcs = {}, {}
        mine = said_by_planner.get(code, {})
        for f in ("as", "af", "pct", "rem", "ef"):
            if mine.get(f) is not None:
                merged[f], srcs[f] = mine[f], "planner's answer"
                continue
            vals = [(ln[f], ln) for ln in lns if ln[f] is not None]
            distinct = {(v.date() if isinstance(v, datetime) else v) for v, _ in vals}
            if len(distinct) > 1:
                desc = "; ".join(f"{ln['src']} row {ln['row']}: {fmt(v) if isinstance(v, datetime) else v}" for v, ln in vals)
                flag(code, "sources disagree", "ERROR", f"{f}: {desc}")
                blocked.add(code)
            if vals:
                merged[f], srcs[f] = vals[-1][0], f"{vals[-1][1]['src']} row {vals[-1][1]['row']}"
        src = ", ".join(sorted({f"{ln['src']} row {ln['row']}" for ln in lns}) + (["planner's answer"] if mine else []))
        AS, AF, pct, rem, ef = (merged.get(k) for k in ("as", "af", "pct", "rem", "ef"))
        for f in ("as", "af"):
            for ln in lns:
                raw = ln.get("unread", {}).get(f)
                if raw and mine.get(f) is None and not same_start(raw, a[f]):
                    flag(code, "date can't be read", "ERROR", f"{'actual start' if f == 'as' else 'actual finish'} is printed as '{raw}'", src)
                    blocked.add(code)
        if not (AS or AF or pct or mine) and not any(ln.get("unread") for ln in lns):
            idle.add(code)
            continue  # the report lists it as not started: nothing to record
        # keep earlier actuals when the report doesn't restate them
        AS = AS or a["as"]
        if mine.get("af") and merged.get("pct") is not None and mine.get("pct") is None:
            merged["pct"] = pct = 100.0  # a finish date from the planner settles the %
        if mine.get("pct") is not None and mine["pct"] < 100 and mine.get("af") is None:
            merged["af"] = AF = None  # a part-done % from the planner means it isn't finished
        mile = a["type"] in ("TT_Mile", "TT_FinMile") and (AS or AF)
        if mile and merged.get("as") and merged.get("af") and merged["as"].date() != merged["af"].date():
            flag(code, "milestone with two dates", "ERROR", f"a milestone happens on one day, the report says {fmt(merged['as'])} and {fmt(merged['af'])}", src)
            blocked.add(code)
        elif mile:
            # a milestone has one date; P6 stores it as both start and finish at 100%
            AS = AF = AF or AS
            merged["af"], pct = AF, 100.0
            merged["as"] = AS if merged.get("as") else None
        if AF and not AS:
            flag(code, "finish without start", "ERROR", f"actual finish {fmt(AF)} but no actual start", src)
            blocked.add(code)
        for lab, d in (("actual start", merged.get("as")), ("actual finish", AF)):
            if d and d.date() > dd.date():
                flag(code, "actual after data date", "ERROR", f"{lab} {fmt(d)} is after the data date {fmt(dd)}", src)
                blocked.add(code)
        if AS and AF and AF < AS:
            flag(code, "finish before start", "ERROR", f"finish {fmt(AF)} before start {fmt(AS)}", src)
            blocked.add(code)
        if a["as"] and merged.get("as") and merged["as"].date() != a["as"].date() and mine.get("as"):
            flag(code, "actual changed", "WARN", f"actual start was {fmt(a['as'])} last update, planner corrected it to {fmt(mine['as'])}", src)
        elif a["as"] and merged.get("as") and merged["as"].date() != a["as"].date():
            flag(code, "actual changed", "ERROR", f"actual start was {fmt(a['as'])} last update, now reported {fmt(merged['as'])}", src)
            blocked.add(code)
        if a["af"] and AF and AF.date() != a["af"].date():
            flag(code, "actual changed", "ERROR", f"actual finish was {fmt(a['af'])} last update, now reported {fmt(AF)}", src)
            blocked.add(code)
        if a["status"] != "TK_Complete" and merged.get("as") and sch.data_date and merged["as"].date() < sch.data_date.date() and not a["as"]:
            flag(code, "backdated start", "WARN", f"start {fmt(merged['as'])} is before last data date {fmt(sch.data_date)} "
                 "but last update showed it not started", src)
        if pct is not None and pct >= 100 and not AF:
            flag(code, "100% with no finish", "ERROR", "reported 100% / complete but no actual finish date", src)
            blocked.add(code)
        if AF and pct is not None and pct < 100:
            flag(code, "finish with % < 100", "ERROR", f"actual finish given but {pct:g}% complete", src)
            blocked.add(code)
        if pct and pct > 0 and not AS:
            flag(code, "progress with no start", "ERROR", f"{pct:g}% reported but no actual start", src)
            blocked.add(code)
        if pct is not None and pct < a["pct"] - 0.01:
            if mine.get("pct") is not None:
                flag(code, "% went down", "WARN", f"{a['pct']:g}% last update, planner confirmed {pct:g}% now", src)
            else:  # real reports do this (90% in June, 85% in July): one of the two is wrong, or work was undone
                flag(code, "% went down", "ERROR", f"{a['pct']:g}% last update, {pct:g}% now", src)
                blocked.add(code)
        if a["status"] == "TK_Complete" and not (AF and a["af"] and AF.date() == a["af"].date()) and not AF and (pct or 0) < 100:
            flag(code, "complete activity reported open", "ERROR", "complete in last update, reported not complete", src)
            blocked.add(code)
        hpd = a["hpd"] or 8.0
        rem_h, rem_note = None, ""
        if AF:
            rem_h, pct = 0.0, 100.0
        elif rem is not None:
            rem_h, rem_note = rem * hpd, "reported"
            if a["rem_h"] and rem_h > a["rem_h"] + 0.01 and (pct or 0) >= a["pct"]:
                flag(code, "remaining grew", "WARN", f"remaining {a['rem_h']/hpd:g}d last update, {rem:g}d now, with progress", src)
        elif ef is not None:
            rem_note = f"expected finish {fmt(ef)}"
        elif AS or pct:
            p = pct if pct is not None else a["pct"]
            lin = round(a["orig_h"] / hpd * (1 - p / 100), 1)
            el = wdays(AS, dd)
            rate = round(el * (100 - p) / p, 1) if p and el else None
            flag(code, "needs remaining forecast", "ASK", f"{p:g}% done, no remaining days given. Planned-rate guess {lin}d"
                 + (f", rate-so-far guess {rate}d" if rate is not None else "") + ". Not applied.", src)
            question(f"act:{code}", code, f"{p:g}% done, how many working days are left? (planned rate says {lin}d"
                     + (f", rate so far says {rate}d" if rate is not None else "") + ")")
        status = "TK_Complete" if AF else ("TK_Active" if AS else a["status"])
        new = {"status": status, "as": AS, "af": AF, "pct": pct if pct is not None else a["pct"], "rem_h": rem_h,
               "ef": ef, "rem_note": rem_note, "src": src}
        if code not in blocked:
            applied[code] = new

    pinned = {m["matched"] for m in matches if m["confidence"] == "HIGH" or (m["confidence"] == "MEDIUM" and m["area"])}
    for m in matches:
      ties = m["_line"].get("_ties") or []
      for c in (m["_line"].get("_ties") or [m["matched"]]) if m["confidence"] == "LOW" else []:
        if c not in applied or c in said_by_planner:
            continue
        ln, n = m["_line"], applied[c]
        diff = []
        if ln["pct"] is not None and abs(ln["pct"] - n["pct"]) > 0.5:
            diff.append(f"% {ln['pct']:g} vs {n['pct']:g}")
        for f in ("as", "af"):
            if ln[f] and n[f] and ln[f].date() != n[f].date():
                diff.append(f"{f} {fmt(ln[f])} vs {fmt(n[f])}")
        # same start date (or: line gives no start and this activity was already running) = probably the same work
        same_work = (ln["as"].date() == n["as"].date()) if ln["as"] and n["as"] else bool(sch.acts[c]["as"])
        if diff and len(ties) > MANY and c in pinned and not same_work:
            # the line can't be pinned to one of many same-named activities; a report by ID or by name + area still stands, but say so
            flag(c, "possible second report", "WARN", f"'{m['reported']}' ({m['source']} row {m['row']}) could be any of "
                 f"{len(ties)} same-named activities; if it's this one it disagrees: {', '.join(diff)}")
        elif diff:
            flag(c, "sources disagree", "ERROR", f"'{m['reported']}' ({m['source']} row {m['row']}) may be this activity and "
                 f"disagrees: {', '.join(diff)}")
            del applied[c]
        else:
            flag(c, "possible second report", "WARN", f"'{m['reported']}' ({m['source']} row {m['row']}) may also describe "
                 "this activity; values agree")

    # activities with no report
    reported = set(claims)
    for code, a in sch.acts.items():
        if code in reported or a["status"] == "TK_Complete" or a["type"] in ("TT_WBS", "TT_LOE"):
            continue
        if a["status"] == "TK_Active":
            flag(code, "no report", "ASK", "in progress last update, nothing reported this period")
            question(f"act:{code}", code, NOTHING)
        elif a["es"] and a["es"].date() < dd.date():
            flag(code, "not started, was due", "INFO", f"forecast to start {fmt(a['es'])}, before the data date; no report")
    # out of sequence (FS predecessor not finished but successor now has progress)
    final = {c: {"as": a["as"], "af": a["af"]} for c, a in sch.acts.items()}
    for c, n in applied.items():
        final[c] = {"as": n["as"], "af": n["af"]}
    for c, n in applied.items():
        if not n["as"] or sch.acts[c]["as"]:
            continue
        for p, typ, _lag in sch.acts[c]["preds"]:
            if typ == "PR_FS" and not final.get(p, {}).get("af"):
                flag(c, "out of sequence", "WARN", f"started but FS predecessor {p} not finished. The scheduled dates depend on Retained "
                     "Logic / Progress Override")

    qs = finish_questions(sch, dd, applied, exc, matches, ask, ans, blocked, question, idle)
    changed = {c: n for c, n in applied.items() if not unchanged(sch.acts[c], n)}
    given = hours.read_answers(answers) if answers else {}
    hrs = hours.plan(sch, changed, given)
    unused = set(given) - {h["key"] for h in hrs}
    if unused:  # say so: the planner typed them in
        codes = {a["id"]: c for c, a in sch.acts.items()}
        for r in [*sch.rsrc, *hours.lump(sch, {i: c for i, c in codes.items() if c not in changed})]:
            if r["taskrsrc_id"] in unused:
                flag(codes.get(r["task_id"], ""), "hours not used", "WARN", f"units given for {sch.rsrc_name.get(r.get('rsrc_id'), 'a resource')}, but this activity isn't being updated")
    write(out, sch, dd, changed, exc, qs, matches, headers, units, hrs)
    dashboard.write(out, dashboard.data(sch, dd, changed, exc, qs, matches, hrs, ans, given, out))
    return {"hours": hrs, "applied": changed, "exceptions": exc, "questions": qs, "matches": matches}


# ---------------------------------------------------------------- output
def unchanged(a, n):
    """The report only repeats what P6 already has."""
    day = lambda d: d.date() if d else None  # noqa: E731
    return (n["status"] == a["status"] and day(n["as"]) == day(a["as"]) and day(n["af"]) == day(a["af"]) and not n["ef"]
            and (n["rem_h"] is None or abs(n["rem_h"] - a["rem_h"]) < 0.01) and (a["pct_type"] == "CP_Drtn" or abs(n["pct"] - a["pct"]) < 0.01))


def write_excel(out, sch, applied, units):
    cals = {c["clndr_id"]: p6_xlsx.day_times(c.get("clndr_data")) for c in xer.read(sch.path).get("CALENDAR", [])}
    hours = {c: cals.get(sch.acts[c]["cal"], ((8, 0), (17, 0))) for c in applied}  # each activity's own working day
    p6_xlsx.write(os.path.join(out, "import-pass1.xlsx"), ["task_code", "status_code", "act_start_date", "act_end_date", "phys_complete_pct"],
                  ["Activity ID", "Activity Status", "Actual Start", "Actual Finish", "Physical % Complete"],
                  [[c, n["status"], p6_xlsx.at(n["as"], hours[c][0]), p6_xlsx.at(n["af"], hours[c][1]), round(n["pct"], 2)] for c, n in sorted(applied.items())])
    p6_xlsx.write_remaining(os.path.join(out, "import-pass2.xlsx"),
                            [(c, n["rem_h"], sch.acts[c]["hpd"], p6_xlsx.at(n["ef"], hours[c][1]))
                             for c, n in sorted(applied.items()) if n["rem_h"] is not None or n["ef"]], units)


def finish_questions(sch, dd, applied, exc, matches, ask, ans, blocked, question, idle=()):
    """Every held activity gets a question; each question gets the finish slip it risks; the riskiest come first."""
    for code in blocked:
        why = [f"{e['check']}: {e['message']}" for e in exc if e["code"] == code and e["severity"] == "ERROR"]
        question(f"act:{code}", code, "Not imported. " + "; ".join(why) + ". What's right?")
    work = {c: questions.workday(d) for c, d in sch.cal_data.items()}
    risk = {}
    for c, a in sch.acts.items():
        n = applied.get(c)
        settled = n and (n["af"] or n["rem_h"] is not None or n["ef"])
        if a["type"] not in ("TT_WBS", "TT_LOE") and not settled:
            risk[c] = questions.slip(a, dd, work.get(a["cal"]) or questions.workday(""))
    covered = set()
    for key, q in ask.items():
        if key.startswith("line:"):
            # only activities still open can be the answer; those already reported are listed in Matches
            q["cands"] = sorted(((c, risk[c]) for c in q["cands"] if c in risk and sch.acts[c]["status"] != "TK_Complete"), 
                                key=lambda x: (-x[1], sch.acts[x[0]]["es"] or dd))
            covered |= {c for c, _ in q["cands"]}
            q["impact"] = max((v for _, v in q["cands"]), default=0.0) if q["code"] else None
            if len(q["cands"]) != 1:
                q["code"] = ""
            # name the villa / floor / zone that tells the candidates apart
            paths = {c: sch.acts[c]["path"] for c, _ in q["cands"]}
            q["place"] = {c: next((x for x in pt if not any(x in o for k, o in paths.items() if k != c)), "") for c, pt in paths.items()}
        else:
            q["impact"] = risk.get(q["code"], 0.0)
    for c in covered:  # a report line that may be this activity is already asked about: don't also say nothing was reported
        q = ask.get(f"act:{c}")
        if q and q["question"] == [NOTHING]:
            del ask[f"act:{c}"]
    # work that was due, that nobody reported, and that would move the finish: no line mentions it, so ask
    for c, v in risk.items():
        if v and c not in covered and c not in idle and f"act:{c}" not in ask:
            question(f"act:{c}", c, f"was due to start {fmt(sch.acts[c]['es'])}, no report. Has it started?")
            if f"act:{c}" in ask:
                ask[f"act:{c}"]["impact"] = v
    for q in ask.values():
        name = f"{q['code']} '{sch.acts[q['code']]['name']}': " if q["key"].startswith("act:") else ""
        q["question"] = name + "; ".join(q["question"])
    return questions.rank(ask.values())


def hours_note(sch, applied, hrs):
    if not hrs:
        return []
    need, est = [h for h in hrs if h["need"]], sum(h["basis"].startswith("estimate") for h in hrs)
    out = [["Resource assignments", len(hrs)], ["   units estimated by P6's own rule, not reported hours", est],
           ["   HOURS NEEDED: actual units not updated, see the Hours sheet", len(need)]]
    money = hours.money_open(sch, applied)
    if money:
        out.append(["   Finished activities that still have expense money remaining (this tool doesn't touch expenses)", ", ".join(money[:20]) + (f" +{len(money) - 20} more" if len(money) > 20 else "")])
    return out


def write(out, sch, dd, applied, exc, qs, matches, headers, units="day", hrs=()):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    os.makedirs(out, exist_ok=True)
    # one XER back into P6; the Excel files are only the fallback (three imports, and P6 reads their units its own way)
    for f in ("import-into-p6.xer", "import-pass1.xlsx", "import-pass2.xlsx"):
        if os.path.exists(os.path.join(out, f)):
            os.remove(os.path.join(out, f))  # never leave a file from an earlier run next to this one
    try:
        p6_update_xer.write(sch.path, os.path.join(out, "import-into-p6.xer"), sch, dd, applied, hrs)
        how = [["2. Back up the project. In P6: File > Import > XER > import-into-p6.xer, Update Existing Project."]]
    except p6_update_xer.CannotWrite as e:
        write_excel(out, sch, applied, units)
        how = [[f"2. No single XER this time: {e}."],
               ["   Back up the project. Import import-pass1.xlsx (dates and %) TWICE (P6 rejects some actual starts the first time), then import-pass2.xlsx."]]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Read me"
    for r in [["Progress update", sch.name], ["Last update file", os.path.basename(sch.path)],
              ["Last data date", fmt(sch.data_date)], ["New data date", fmt(dd)],
              ["Lines ready to import", len(applied)], ["Exceptions", len(exc)], ["Questions", len(qs)]] + hours_note(sch, applied, hrs) + [[],
              ["How to use"], ["1. Fill in the yellow ANSWER cells on the Questions sheet, top rows first: they can move the project finish."],
              ["   Save a copy, then re-run with --answers <that copy>. Answers are checked like any other report."]] + how + [
              ["3. Set the data date to the new data date and run Tools > Schedule in P6. Check the scheduling option (Retained Logic)."],
              ["4. Export the project as XER and run scripts/verify.py: it checks P6 stored every value."],
              ["5. Forecast dates come from P6, not from this file."], [], ["Report columns recognised"]] + \
            [[k, ", ".join(v)] for k, v in headers.items()]:
        ws.append(r)
    ws["A1"].font = Font(bold=True, size=14)

    def sheet(title, fields, labels, rows):
        s = wb.create_sheet(title)
        s.append(fields)
        s.append(labels)
        for c in s[1] + s[2]:
            c.font = Font(bold=True)
        for r in rows:
            s.append(r)
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(60, max(10, max(len(str(c.value or "")) for c in col) + 2))
        return s

    p1 = [[c, n["status"], fmt(n["as"]), fmt(n["af"]), round(n["pct"], 2)] for c, n in sorted(applied.items())]
    sheet("P6 pass 1", ["task_code", "status_code", "act_start_date", "act_end_date", "phys_complete_pct"],
          ["Activity ID", "Status", "Actual Start", "Actual Finish", "Physical % Complete"], p1)
    p2 = [[c, round(n["rem_h"], 2) if n["rem_h"] is not None else "", fmt(n["ef"]), n["rem_note"]]
          for c, n in sorted(applied.items()) if n["rem_h"] is not None or n["ef"]]
    sheet("P6 pass 2", ["task_code", "remain_drtn_hr_cnt", "expect_end_date", "(note, delete before import)"],
          ["Activity ID", "Remaining Duration (h)", "Expected Finish", "From"], p2)
    fill = {"ERROR": "F8CBAD", "WARN": "FFE699", "ASK": "BDD7EE", "INFO": "EDEDED"}
    s = sheet("Exceptions", ["severity", "activity", "name", "check", "message", "source"],
              ["Severity", "Activity", "Name", "Check", "What's wrong", "Report line"],
              [[e["severity"], e["code"], sch.acts.get(e["code"], {}).get("name", ""), e["check"], e["message"], e["source"]]
               for e in sorted(exc, key=lambda e: ("ERROR", "ASK", "WARN", "INFO").index(e["severity"]))])
    for row in s.iter_rows(min_row=3):
        if row[0].value in fill:
            row[0].fill = PatternFill("solid", fgColor=fill[row[0].value])
    s = sheet("Questions", questions.FIELDS, questions.LABELS, questions.rows(qs))
    for row in s.iter_rows(min_row=3):
        if isinstance(row[1].value, (int, float)) and row[1].value > 0:
            row[1].fill = PatternFill("solid", fgColor="F8CBAD")
        for c in row[5:11]:
            c.fill = PatternFill("solid", fgColor="FFF2CC")
    s.freeze_panes = "C3"
    if hrs:
        s = sheet("Hours", hours.FIELDS, hours.LABELS, hours.rows(hrs))
        for row in s.iter_rows(min_row=3):
            if row[1].value != "ok":
                row[1].fill = PatternFill("solid", fgColor="F8CBAD")
            row[11].fill = PatternFill("solid", fgColor="FFF2CC")
        s.freeze_panes = "D3"
    sheet("Matches", ["source", "row", "reported", "area", "matched", "name", "confidence", "why"],
          ["Report", "Row", "Reported as", "Area", "Matched to", "P6 name", "Confidence", "Why"],
          [[m[k] for k in ("source", "row", "reported", "area", "matched", "name", "confidence", "why")] for m in matches])
    log = []
    for c, n in sorted(applied.items()):
        a = sch.acts[c]
        for lab, old, new in (("Status", a["status"], n["status"]), ("Actual Start", fmt(a["as"]), fmt(n["as"])),
                              ("Actual Finish", fmt(a["af"]), fmt(n["af"])), ("% Complete", f"{a['pct']:g}", f"{n['pct']:g}"),
                              ("Remaining (d)", f"{a['rem_h']/(a['hpd'] or 8):g}", "" if n["rem_h"] is None else f"{n['rem_h']/(a['hpd'] or 8):g}")):
            if new != "" and str(old) != str(new):
                log.append([c, a["name"], lab, old, new, n["src"], "", ""])
    sheet("Change log", ["activity", "name", "field", "before", "after", "source", "reason", "approved"],
          ["Activity", "Name", "Field", "Before", "After", "Report line", "Reason (planner)", "Approved (Y/N)"], log)
    path = os.path.join(out, "progress-update.xlsx")
    wb.save(path)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump({"applied": {c: {k: (fmt(v) if isinstance(v, datetime) else v) for k, v in n.items()} for c, n in applied.items()},
                   "hours": list(hrs), "exceptions": exc, "questions": qs}, fh, indent=1)
    return path


def main():
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--xer", required=True)
    ap.add_argument("--data-date", required=True)
    ap.add_argument("--reports", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--answers", help="answers.json saved from dashboard.html, or progress-update.xlsx with the ANSWER columns filled in")
    ap.add_argument("--p6-units", choices=["day", "hour"], default="day", help="how your P6 shows durations (User Preferences > Time Units)")
    ap.add_argument("--monthfirst", action="store_true", help="dates like 04/05/2013 are month/day")
    a = ap.parse_args()
    r = run(a.xer, datetime.strptime(a.data_date, "%Y-%m-%d"), a.reports, a.out, dayfirst=not a.monthfirst, units=a.p6_units, answers=a.answers)
    sev = {}
    for e in r["exceptions"]:
        sev[e["severity"]] = sev.get(e["severity"], 0) + 1
    hs = r["hours"]
    if hs:
        print(f"resource assignments {len(hs)}: {sum(h['need'] for h in hs)} need actual units from the planner (Hours sheet)")
    print(f"ready to import {len(r['applied'])} | exceptions {sev} | questions {len(r['questions'])} -> {a.out}")


if __name__ == "__main__":
    main()
