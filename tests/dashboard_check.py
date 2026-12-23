"""answers.json from the dashboard must give exactly the same update as the same answers in the workbook, and bad files must be refused.

  py tests/dashboard_check.py [outdir] [resources|jungle]
"""
import json, os, re, sys, tempfile
from datetime import datetime
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import openpyxl
import update

out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
T = os.path.join(ROOT, "p6-test")
JOBS = [("resources", T + "/resources/1-porto-before.xer", "2012-06-13", [T + "/resources/tool-output-final/report.csv"], T + "/resources/hours-filled-in.xlsx"),
        ("jungle", T + "/jungle/1-jungle-june.xer", "2010-07-20", [T + "/jungle/reports/subcontractor.xlsx", T + "/jungle/reports/site-meeting.csv"], T + "/jungle/with-answers/questions-answered.xlsx")]


def page(o):
    s = open(o + "/dashboard.html", encoding="utf-8").read()
    return json.loads(re.search(r"^const D=(.*);$", s, re.M).group(1))


def to_json(d, path, **over):
    c = d["carried"]
    json.dump({"project": d["project"], "date": d["date"], "questions": [{"key": k, "n": k, "activity": "", **v} for k, v in c["questions"].items()],
               "hours": [{"key": k, "a_actual": v, "last_actual": 0} for k, v in c["hours"].items()], **over}, open(path, "w"))


def refused(f):
    try:
        f()
    except SystemExit as e:
        return str(e)
    raise AssertionError("a bad answers file was accepted")


for name, x, dd, reps, book in JOBS:
    if len(sys.argv) > 2 and name != sys.argv[2]:
        continue
    reps = [r if os.path.exists(r) else next(os.path.join(p, f) for p, _, fs in os.walk(T + "/" + name) for f in fs if f == os.path.basename(r)) for r in reps]
    dd, o = datetime.strptime(dd, "%Y-%m-%d"), f"{out}/{name}"
    update.run(x, dd, reps, o + "/none")
    a = update.run(x, dd, reps, o + "/book", answers=book)
    d = page(o + "/book")
    assert d["carried"]["questions"] or d["carried"]["hours"]
    to_json(d, o + "/answers.json")
    b = update.run(x, dd, reps, o + "/json", answers=o + "/answers.json")
    for f in ("result.json", "import-into-p6.xer"):
        assert open(f"{o}/book/{f}", "rb").read() == open(f"{o}/json/{f}", "rb").read(), f
    assert page(o + "/json")["carried"] == d["carried"]
    assert len(d["questions"]) == len(a["questions"]) and set(c for c, v in d["acts"].items() if v["new"]) == set(a["applied"])
    for over in ({"date": "2001-01-01"}, {"project": "other"}, {"questions": "x"}, {"questions": [{"key": "act:" + next(iter(d["acts"])), "a_days": "soon"}]}, {"hours": [{"key": "1", "a_actual": -4}]}):
        to_json(d, o + "/bad.json", **over)
        print("  refused:", refused(lambda: update.run(x, dd, reps, o + "/bad", answers=o + "/bad.json"))[-90:])
    print(name, "workbook and json identical:", len(a["applied"]), "updated,", len(d["carried"]["questions"]), "answers,", len(d["carried"]["hours"]), "hours,", len(a["questions"]), "still open")
print("PASS")
