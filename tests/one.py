"""One real pair, end to end:  py tests/one.py prev.xer next.xer outdir [seed]"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import make_reports, score, update, xer
p, n, o = sys.argv[1:4]
make_reports.build(p, n, o + "/reports", int(sys.argv[4]) if len(sys.argv) > 4 else 1)
T = xer.Schedule(n)
update.run(p, T.data_date, [o + "/reports/subcontractor.xlsx", o + "/reports/site-meeting.csv"], o + "/tool-output")
s = score.score(o + "/reports/key.json", o + "/tool-output/result.json")
print(json.dumps(s, default=str)[:3000])
r = json.load(open(o + "/tool-output/result.json"))
print("in progress:", [(c, c in r["applied"], T.acts[c]["rem_h"]) for c in T.acts if T.acts[c]["status"] == "TK_Active"])
