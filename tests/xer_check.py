"""The single-file XER against P6's own export after the same update went in through Excel, and byte-for-byte against the source."""
import os, sys, tempfile
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import json
import p6_update_xer as w, xer
FIELDS = ("status_code", "act_start_date", "act_end_date", "phys_complete_pct", "remain_drtn_hr_cnt")
OK = set(FIELDS) | set(w.CLEARED) | {"expect_end_date"}


def load(result):
    d = lambda v: datetime.strptime(v, "%Y-%m-%d") if v else None  # noqa: E731
    return {c: {**n, "as": d(n["as"]), "af": d(n["af"]), "ef": d(n["ef"])} for c, n in json.load(open(result, encoding="utf-8"))["applied"].items()}


def check(src, result, p6, dd):
    ap, dst = load(result), os.path.join(tempfile.mkdtemp(), "x.xer")
    w.write(src, dst, xer.Schedule(src), datetime.strptime(dd, "%Y-%m-%d"), ap)
    a, b = open(src, "rb").read().split(b"\n"), open(dst, "rb").read().split(b"\n")
    assert len(a) == len(b)
    changed = sum(x != y for x, y in zip(a, b))
    S, M, P = ({r["task_code"]: r for r in xer.read(f)["TASK"]} for f in (src, dst, p6))
    stray = [(c, f) for c in S for f in S[c] if S[c][f] != M[c][f] and (c not in ap or f not in OK)]
    def num(v):
        try:
            return round(float(v), 2)
        except ValueError:
            return v
    diff = [(c, f, M[c][f], P[c][f]) for c in ap for f in FIELDS if num(M[c][f][:10] if "date" in f else M[c][f]) != num(P[c][f][:10] if "date" in f else P[c][f])]
    print(f"{os.path.basename(src)}: {len(ap)} activities, {changed} lines changed (want {len(ap) + 1}), stray changes {len(stray)}, differs from P6's own record {len(diff)}", diff[:5])


check("p6-test/jungle/1-jungle-june.xer", "p6-test/jungle/with-answers/result.json", "p6-test/jungle/Jungle.xer", "2010-07-20")
check("p6-test/C2016-07/1-import-this-baseline.xer", "p6-test/C2016-07/tool-output/result.json", "p6-test/C2016-07/after-f9.xer", "2014-11-04")
