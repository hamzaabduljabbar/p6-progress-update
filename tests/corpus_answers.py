"""Answer loop on a spread of DSLIB pairs:  py tests/corpus_answers.py <root> --shard i/n [--every 8]"""
import argparse, collections, glob, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import answer
ap = argparse.ArgumentParser(); ap.add_argument("root"); ap.add_argument("--shard", default="0/1"); ap.add_argument("--every", type=int, default=8)
a = ap.parse_args(); i, n = map(int, a.shard.split("/"))
pairs = [(p, q) for d in sorted(glob.glob(a.root + "/*")) for f in [sorted(glob.glob(d + "/*.xer"))] for p, q in zip(f, f[1:])][::a.every][i::n]
t, prob = collections.Counter(), []
for k, (p, q) in enumerate(pairs):
    try:
        log, left, res, _ = answer.play(p, q, tempfile.mkdtemp(), 1)
        t["pairs"] += 1; t["q_first"] += log[0]["questions"]; t["risky_first"] += log[0]["risky"]; t["imported_first"] += log[0]["imported"]
        t["imported_last"] += log[-1]["imported"]; t["left"] += len(left); t["wrong"] += sum(len(x["wrong"]) for x in log)
        for x in log:
            if x["wrong"]: prob.append((q[-28:], x["wrong"][:3]))
        t["left_real_error"] += sum(any(e["code"] == c and e["severity"] == "ERROR" for e in res["exceptions"]) for c in left)
        silent = [c for c in left if not any(e["code"] == c and e["severity"] == "ERROR" for e in res["exceptions"])]
        if silent: prob.append((q[-28:], "left without error", silent[:5]))
    except (Exception, SystemExit) as e:
        t["crash"] += 1; prob.append((q[-28:], repr(e)[:150]))
print("RESULT", json.dumps({"t": t, "prob": prob}, default=str))
