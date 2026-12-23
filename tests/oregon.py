"""Real pair: Oregon DOT OR58 bridges, contractor's P6 printouts 31 Oct 2024 -> 16 Jan 2025. 06 becomes the schedule, 07 is the report.
Truth for 07 comes from a second PDF engine (PyMuPDF, test only), not from our reader."""
import json, os, pickle, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from datetime import datetime
import read_pdf, update, xer
R = "tests/real/oregon/"


def cached(n):
    f = f"out/oregon-{n}.pkl"
    if not os.path.exists(f) or os.path.getmtime(f) < os.path.getmtime("scripts/read_pdf.py"):
        pickle.dump(read_pdf.table(f"{R}update-{n}.pdf"), open(f, "wb"))
    return pickle.load(open(f, "rb"))


def second_engine(n, ids, spans):
    """ID -> (remaining, actual start, actual finish) from PyMuPDF words on the ID's own line, by column span."""
    import pymupdf
    out = {}
    for page in pymupdf.open(f"{R}update-{n}.pdf"):
        ws = []
        for w in page.get_text("words"):  # the pages are stored sideways
            r = pymupdf.Rect(w[:4]) * page.rotation_matrix
            r.normalize()
            ws.append((r.x0, (r.y0 + r.y1) / 2, r.x1, w[4]))
        for x, y, x1, t in ws:
            if x > 100:
                continue
            row = sorted((a, c, s) for a, b, c, s in ws if abs(b - y) < 2.5)
            code = " ".join(s for a, c, s in row if a < spans["name"])
            if code not in ids or code in out:
                continue
            cell = lambda k: "".join(dict.fromkeys(s for a, c, s in row if spans[k][0] <= (a + c) / 2 < spans[k][1]))  # noqa: E731
            out[code] = (cell("rem"), cell("as"), cell("af"))
    return out


def day(s):
    return update.pdate(s)[0]


def build_xer(dst):
    """The 06 printout as a P6 file. Cut-off years are filled from 07 where day and month repeat: test fixture only."""
    h, rows, _ = cached("06")
    later = {r[0]: r for r in cached("07")[1]}
    t, w, acts, unk = [], {}, [], 0
    for i, r in enumerate(rows):
        area = r[-2].split(" > ")[-1]
        w.setdefault(r[-2], (5000 + len(w), area))
        v = []
        for k in (4, 5):
            raw = r[k].replace("[cut off]", "")
            d = day(raw) if raw and "[cut off]" not in r[k] else None
            if raw and d is None:
                o = day(later[r[0]][k]) if r[0] in later and later[r[0]][k] else None
                d = o if o and o.strftime("%d-%b-%y").startswith(raw) else None
                unk += d is None
            v.append(d)
        s = "TK_Complete" if r[5] else ("TK_Active" if r[4] else "TK_NotStart")
        rem, orig = (float(x or 0) * 8 for x in (r[3], r[2]))
        es = max((d for d in (day(f"{r[6].replace('[cut off]', '')}{y}") for y in ("4", "5")) if d), key=lambda d: (d <= (day(r[7]) or d), d), default=None) if "[cut off]" in r[6] else day(r[6])
        f = lambda d, hh: d.strftime(f"%Y-%m-%d {hh}") if d else ""  # noqa: E731
        acts.append([7000 + i, 1, w[r[-2]][0], 1, 100 if s == "TK_Complete" else 0, "CP_Drtn", "TT_Task" if r[2] != "0" or (r[4] and r[5]) else ("TT_FinMile" if r[7] and not r[6] else "TT_Mile"), s, r[0], r[1], float(r[11]) * 8 if re.fullmatch(r"-?\d+", r[11]) else "",
                     rem, orig, f(v[0], "08:00"), f(v[1], "17:00"), f(es, "08:00"), "", "", "", "", "", ""])
    out = ["ERMHDR\t23.12", "%T\tPROJECT", "%F\tproj_id\tproj_short_name\tlast_recalc_date\tclndr_id", "%R\t1\tOR58\t2024-10-31 00:00\t1",
           "%T\tCALENDAR", "%F\tclndr_id\tday_hr_cnt\tclndr_data", "%R\t1\t8\t", "%T\tPROJWBS", "%F\twbs_id\tproj_id\twbs_name\tparent_wbs_id"]
    out += [f"%R\t{i}\t1\t{n}\t" for i, n in w.values()]
    out += ["%T\tTASK", "%F\t" + "\t".join("task_id proj_id wbs_id clndr_id phys_complete_pct complete_pct_type task_type status_code task_code task_name total_float_hr_cnt remain_drtn_hr_cnt target_drtn_hr_cnt act_start_date act_end_date early_start_date early_end_date restart_date reend_date expect_end_date rem_late_start_date rem_late_end_date".split())]
    out += ["%R\t" + "\t".join(map(str, a)) for a in acts] + ["%E"]
    open(dst, "w", encoding="cp1252", errors="replace").write("\n".join(out) + "\n")
    print(f"06: {len(rows)} activities, {unk} actual dates with an unknown year left blank")


if __name__ == "__main__":
    ids07 = {r[0]: r for r in cached("07")[1]}
    spans = {"name": 105, "rem": (296, 332.7), "as": (332.7, 365.5), "af": (365.5, 399)}
    two = second_engine("07", ids07, spans)
    bad = [(c, ids07[c][3:6], v) for c, v in two.items() if tuple(ids07[c][3:6]) != v]
    print(f"07: {len(ids07)} activity IDs, second engine found {len(two)}, disagree on remaining/start/finish: {len(bad)}", bad[:8])
    print("   not found by it:", [c for c in ids07 if c not in two][:10])
    os.makedirs("out/oregon", exist_ok=True)
    build_xer("out/oregon/october.xer")
    parsed = cached("07")
    read_pdf.table = lambda _p: parsed  # already read above; parsing the Gantt takes ~40 s
    res = update.run("out/oregon/october.xer", datetime(2025, 1, 16), [R + "update-07.pdf"], "out/oregon/run")
    S, A = xer.Schedule("out/oregon/october.xer").acts, res["applied"]
    wrong = []
    for c, n in A.items():
        rem, a, f = two.get(c, (None,) * 3)
        ok = rem is not None and day(a) == (n["as"] if a else None) and day(f) == n["af"] and (n["af"] or abs(float(rem) * 8 - n["rem_h"]) < 0.01)
        if a == "" and S[c]["as"] and n["as"] == S[c]["as"]:
            ok = day(f) == n["af"]
        if S[c]["type"] != "TT_Task" and n["as"] == n["af"]:
            ok = day(a or f) == n["af"]
        if not ok:
            wrong.append((c, str(n["as"])[:10], str(n["af"])[:10], n["rem_h"], two.get(c)))
    new = [c for c, n in A.items() if (n["status"], n["rem_h"]) != (S[c]["status"], S[c]["rem_h"])]
    from collections import Counter
    print("applied", len(A), "of which really changed", len(new), Counter(A[c]["status"] for c in new), "| wrong", len(wrong), wrong[:6])
    print(Counter((e["severity"], e["check"]) for e in res["exceptions"]))
    for e in [e for e in res["exceptions"] if e["severity"] == "ERROR"][:25]:
        print("  ", e["code"], e["check"], "|", e["message"][:150])
    print(len(res["questions"]), "questions; top:")
    for q in res["questions"][:12]:
        print("  ", q["impact"], q["question"][:190])
    print("matches", Counter(m["confidence"] for m in res["matches"]))
