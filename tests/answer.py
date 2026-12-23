"""Play the planner: answer every question from the real next update, re-run, repeat until nothing new is asked.

  py tests/answer.py prev.xer next.xer outdir [seed] [--top N]     (--top N answers only the N highest-ranked each round)
"""
import json, os, shutil, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import openpyxl
import make_reports, questions, score, update, xer


def fill(book, key, T, top=None):
    """Write answers into the ANSWER cells the way a planner would. Returns how many were filled."""
    wb = openpyxl.load_workbook(book)
    ws = wb["Questions"]
    col = {f: i + 1 for i, f in enumerate(questions.FIELDS)}
    n = 0
    for r in range(3, ws.max_row + 1):
        k = ws.cell(r, col["key"]).value
        if not k or (top and r - 2 > top):
            continue
        code = key["lines"][k[5:]] if k.startswith("line:") else k[4:]
        a = T.acts[code]
        put = lambda f, v: ws.cell(r, col[f]).__setattr__("value", v)  # noqa: E731
        if a["status"] == "TK_NotStart":
            put("a_none", "x")
        else:
            if k.startswith("line:"):
                put("a_id", code)
            put("a_start", a["as"].strftime("%Y-%m-%d"))
            if a["af"]:
                put("a_finish", a["af"].strftime("%Y-%m-%d"))
            else:
                put("a_pct", f"{a['pct']}%")
                put("a_days", round(a["rem_h"] / a["hpd"], 4))
        n += 1
    wb.save(book)
    return n


def merge(old, new):
    """Carry earlier answers forward: the re-run only lists what's still open."""
    if not old:
        return
    a, b = openpyxl.load_workbook(old), openpyxl.load_workbook(new)
    have = {r[-1] for r in b["Questions"].iter_rows(min_row=3, values_only=True)}
    for r in a["Questions"].iter_rows(min_row=3, values_only=True):
        if r[-1] not in have and any(r[5:11]):
            b["Questions"].append(r)
    b.save(new)


def play(p, n, o, seed=1, top=None, rounds=5, quiet=False):
    key = make_reports.build(p, n, o + "/reports", seed)
    T, reps = xer.Schedule(n), [o + "/reports/subcontractor.xlsx", o + "/reports/site-meeting.csv"]
    ans, log = None, []
    for i in range(rounds):
        res = update.run(p, T.data_date, reps, o + f"/round{i}", answers=ans)
        s = score.score(o + "/reports/key.json", o + f"/round{i}/result.json")
        A = res["applied"]
        bad = [(c, f, str(x[f]), str(T.acts[c][f])) for c, x in A.items() for f in ("status", "as", "af", "pct", "rem_h")
               if (abs((x[f] or 0) - T.acts[c][f]) > 0.51 if f in ("pct", "rem_h") and x[f] is not None else
                   f not in ("pct", "rem_h") and str(x[f])[:10] != str(T.acts[c][f])[:10])]
        log.append({"questions": len(res["questions"]), "risky": sum(bool(q["impact"]) for q in res["questions"]), "imported": len(A), "wrong": bad})
        nxt = o + f"/answers{i}.xlsx"
        shutil.copy(o + f"/round{i}/progress-update.xlsx", nxt)
        merge(ans, nxt)
        before = json.dumps(sorted(ans_keys(ans))) if ans else ""
        fill(nxt, key, T, top)
        ans = nxt
        if json.dumps(sorted(ans_keys(ans))) == before:
            break
    truth = [c for c, a in T.acts.items() if a["status"] != "TK_NotStart" and (c in key["truth"])]
    return log, [c for c in truth if c not in A], res, s


def ans_keys(path):
    return [r[-1] for r in openpyxl.load_workbook(path)["Questions"].iter_rows(min_row=3, values_only=True) if any(r[5:11])]


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else None
    a = [x for x in a if not (top and x == str(top) and sys.argv[sys.argv.index(x) - 1] == "--top")]
    log, left, res, _ = play(a[0], a[1], a[2], int(a[3]) if len(a) > 3 else 1, top)
    for i, x in enumerate(log):
        print("round", i, x)
    print("not imported:", left)
    for e in res["exceptions"]:
        if e["severity"] == "ERROR":
            print("  ", e["code"], e["check"], e["message"])
