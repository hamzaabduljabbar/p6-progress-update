"""The traps real written reports set, on a made-up report.   py tests/claims_check.py"""
import csv, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import claims, read_text

T = tempfile.mkdtemp()
src = os.path.join(T, "r.txt")
open(src, "w", encoding="utf-8").write("""1.0 PROGRAMME
CURRENT PROGRESS:
Roof 1
\u27a2 Old slates removed from site.
\u27a2 New insulation installed.
Roof 2
\u27a2 New insulation installed.
Roof 3
\u27a2 To commence after completion of Roof 2.
PROGRESS IN THE NEXT PERIOD:
Roof 3
\u27a2 Old slates removed from site.
\u27a2 Rooflights installed on 3 July 2026.
2.0 WEATHER
Gutters on Roof 2 were completed on 5 June 2026.
""")
txt = read_text.write(src, T + "/job")


def run(*rows):
    f = os.path.join(T, "c.csv")
    with open(f, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([claims.COLS] + [list(r) + [""] * (10 - len(r)) for r in rows])
    return claims.check(txt, f)


INS, OLD = ("New insulation installed", "Insulation"), ("Old slates removed from site", "Old slates")
rows, bad, _, missed = run(("p1 l5", *INS, "Roof 1", "", "done"))
assert not bad and rows[0][-1] == "p1 l5", (bad, rows)
assert [m.split(":")[0] for m in missed] == ["p1", "p1 l4", "p1 l7"], missed  # gutters, roof 1 slates and the other roof's line is still listed, next period's work is not
for row, why in ((("p1 l12", *OLD, "Roof 3", "", "done"), "planned work"),
                 (("p1 l13", "Rooflights installed on 3 July 2026", "Rooflights", "Roof 3", "", "done", "", "2026-07-03"), "planned work"),
                 (("p1 l7", *INS, "Roof 1", "", "done"), "under 'Roof 2'"),
                 (("p1", *INS, "Roof 1", "", "done"), "2 times")):
    rows, bad, *_ = run(row)
    assert not rows and why in bad[0], (row, rows, bad)
rows, bad, *_ = run(("p1 l12", *OLD, "Roof 3", "", "unclear"))  # allowed, but only as a question that names the heading
assert not bad and "NEXT PERIOD" in rows[0][7], rows
rows, bad, *_ = run(("p1 l15", "Gutters on Roof 2 were completed on 5 June 2026", "Gutters", "Roof 2", "", "done", "", "2026-06-05"))
assert not bad and not rows[0][7], (bad, rows)  # the section after 'next period' is about this period again
print("PASS: planned work, wrong headings and repeated sentences are all caught")
