"""Run every consecutive update pair of every DSLIB project: make reports from N+1, run the tool on N, score.

  py -I tests/corpus.py <dslib xer root> [--seeds 2]
"""
import argparse
import glob
import json
import os
import sys
import tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import make_reports  # noqa: E402
import score  # noqa: E402
import update  # noqa: E402
import xer  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("root")
ap.add_argument("--seeds", type=int, default=1)
ap.add_argument("--shard", default="0/1", help="i/n: run every n-th project, so shards can run side by side")
a = ap.parse_args()
shard, nshard = map(int, a.shard.split("/"))
tot = Counter()
planted, missed, fg, wrong, crashes = Counter(), [], [], [], []
tmp = tempfile.mkdtemp()
for proj in sorted(glob.glob(os.path.join(a.root, "*")))[shard::nshard]:
    files = sorted(glob.glob(os.path.join(proj, "*.xer")))
    for p, n in zip(files, files[1:]):
        for seed in range(1, a.seeds + 1):
            case = os.path.join(tmp, f"{os.path.basename(proj)}-{os.path.basename(n)}-{seed}")
            try:
                key = make_reports.build(p, n, case, seed)
                if not key["truth"]:
                    continue
                dd = xer.Schedule(n).data_date
                update.run(p, dd, [os.path.join(case, "subcontractor.xlsx"), os.path.join(case, "site-meeting.csv")],
                           case + "-out")
                s = score.score(os.path.join(case, "key.json"), os.path.join(case + "-out", "result.json"))
            except Exception as e:  # noqa: BLE001
                crashes.append((case, repr(e)))
                continue
            tot["pairs"] += 1
            tot["lines"] += s["lines"]
            tot["imported"] += s["imported"]
            tot["right"] += s["imported_right"]
            for f, v in s["fields"].items():
                x, y = map(int, v.split("/"))
                tot[f + "_ok"] += x
                tot[f + "_n"] += y
            for c in json.load(open(os.path.join(case, "key.json")))["planted"]:
                planted[c["check"]] += 1
            for m in s["missed"]:
                missed.append((os.path.basename(case), m))
            for m in s["held_not_named"]:
                planted["held:" + m[1]] += 1
            fg += [(os.path.basename(case), c) for c in s["false_green"]]
            wrong += [(os.path.basename(case), w) for w in s["wrong"]]
print(json.dumps({"totals": tot, "planted": planted, "missed": missed[:20], "n_missed": len(missed),
                  "false_green": fg[:20], "n_false_green": len(fg), "wrong": wrong[:20], "n_wrong": len(wrong),
                  "crashes": crashes[:10], "n_crashes": len(crashes)}, indent=1, default=str))
