"""Score a run against the answer key: did the import rebuild N+1's real status, and was every planted error caught?

  py -I scripts/score.py tests/case/key.json out/case/result.json
"""
import json
import sys


def score(key_path, res_path):
    key, res = json.load(open(key_path, encoding="utf-8")), json.load(open(res_path, encoding="utf-8"))
    planted = {p["code"] for p in key["planted"]}
    app = res["applied"]
    n = right = wrong = 0
    fld = {"as": [0, 0], "af": [0, 0], "pct": [0, 0], "rem_d": [0, 0]}
    wrong_list = []
    for c, t in key["truth"].items():
        if c in planted:
            continue
        n += 1
        a = app.get(c)
        if not a:
            continue
        ok = True
        for f in fld:
            if f == "rem_d":
                if a.get("rem_h") is None:
                    continue
                hpd = 8.0
                got, exp = a["rem_h"] / hpd, t["rem_d"]
                good = abs(got - exp) < 0.05
            elif f == "pct":
                got, exp = a["pct"], t["pct"]
                good = abs(got - exp) <= 0.5
            else:
                got, exp = a.get(f) or "", t[f] or ""
                good = got == exp
            fld[f][0] += 1
            fld[f][1] += good
            if not good:
                ok = False
                wrong_list.append((c, f, got, exp))
        right += ok
        wrong += not ok
    exc = {(e["code"], e["check"]) for e in res["exceptions"]}
    held = {q["code"] for q in res["questions"]}
    caught = [(p["code"], p["check"], (p["code"], p["check"]) in exc) for p in key["planted"]]
    held_only = [c for c in caught if not c[2] and c[0] not in app]
    false_green = [p["code"] for p in key["planted"] if p["check"] != "no report" and p["code"] in app
                   and p["check"] not in ("sources disagree",)]
    false_green += [p["code"] for p in key["planted"] if p["check"] == "sources disagree" and p["code"] in app]
    return {"lines": n, "imported": right + wrong, "imported_right": right, "imported_wrong": wrong,
            "fields": {f: f"{v[1]}/{v[0]}" for f, v in fld.items()}, "planted_caught": f"{sum(c[2] for c in caught)}/{len(caught)}",
            "held_not_named": held_only, "missed": [c for c in caught if not c[2] and c not in held_only], "false_green": false_green, "wrong": wrong_list[:10]}


if __name__ == "__main__":
    print(json.dumps(score(sys.argv[1], sys.argv[2]), indent=1, default=str))
