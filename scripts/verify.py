"""After importing into P6: did P6 store what we gave it, and nothing else?

  py scripts/verify.py last-update.xer exported-from-p6.xer tool-output/result.json
"""
import json
import sys

import xer


def durations(before, after):
    """Original durations P6 changed on import. It does this when the planned dates and the calendar don't give the stored duration."""
    O, P = xer.Schedule(before), xer.Schedule(after)
    return [(c, a["orig_h"] / (a["hpd"] or 8), P.acts[c]["orig_h"] / (a["hpd"] or 8)) for c, a in O.acts.items()
            if c in P.acts and abs(a["orig_h"] - P.acts[c]["orig_h"]) > 0.05]


def verify(before, after, result):
    O, P = xer.Schedule(before), xer.Schedule(after)
    res = json.load(open(result, encoding="utf-8"))
    ap = res["applied"]
    day = lambda v: str(v)[:10] if v else ""  # noqa: E731
    bad = []
    for c, n in ap.items():
        a = P.acts.get(c)
        if not a:
            bad.append((c, "missing", "", ""))
            continue
        for k in ("status", "as", "af"):
            if day(a[k]) != day(n[k]) if k != "status" else a[k] != n[k]:
                bad.append((c, k, n[k], a[k]))
        if n["rem_h"] is not None and abs(a["rem_h"] - n["rem_h"]) > 0.06:
            x = a["rem_h"] / n["rem_h"] if n["rem_h"] else 0
            hint = "  <- P6 read hours as days: use --p6-units day" if abs(x - a["hpd"]) < 0.05 else (
                "  <- P6 read days as hours: use --p6-units hour" if x and abs(x - 1 / a["hpd"]) < 0.01 else "")
            bad.append((c, "remaining h", n["rem_h"], f"{a['rem_h']}{hint}"))
        # Duration % activities: P6 works % out from remaining duration and doesn't keep a physical %
        if a["pct_type"] == "CP_Drtn":
            got = 100.0 if a["af"] else (100 * (1 - a["rem_h"] / a["orig_h"]) if a["orig_h"] else 0)
            if n["rem_h"] is not None and a["orig_h"] and abs(got - n["pct"]) > 1:
                bad.append((c, "duration %", n["pct"], round(got, 1)))
        elif abs(a["pct"] - n["pct"]) > 0.5:
            bad.append((c, "physical %", n["pct"], a["pct"]))
    touched = [(c, k) for c, a in P.acts.items() if c in O.acts and c not in ap
               for k in ("status", "as", "af", "pct", "rem_h") if a[k] != O.acts[c][k]]
    # resource units: P6 gives assignments new numbers on import, so compare per activity, resource and planned units
    def units(S, r):
        c = by[id(S)].get(r["task_id"])
        return c, (S.rsrc_name.get(r.get("rsrc_id"), ""), round(xer.num(r.get("target_qty"), 0) or 0, 1))
    by = {id(S): {a["id"]: c for c, a in S.acts.items()} for S in (O, P)}
    val = lambda r: (xer.num(r.get("act_reg_qty"), 0) or 0, xer.num(r.get("remain_qty"), 0) or 0)  # noqa: E731
    want, got, old = {}, {}, {}
    hrs = {h["key"]: h for h in res.get("hours", [])}
    for r in O.rsrc:
        c, k = units(O, r)
        h = hrs.get(r["taskrsrc_id"])
        want.setdefault((c, k), []).append((h["actual"], h["remaining"]) if h else val(r))
    for r in P.rsrc:
        got.setdefault(units(P, r), []).append(val(r))
    for (c, k), w in want.items():
        g = sorted(got.get((c, k), []))
        if c and (len(g) != len(w) or any(abs(x - y) > max(0.02, abs(x) * 1e-4) for a, b in zip(sorted(w), g) for x, y in zip(a, b))):
            if c in ap:
                bad.append((c, f"units of {k[0]} (actual, remaining)", sorted(w), g))
            else:
                touched.append((c, f"units of {k[0]}"))
    return len(ap), bad, touched


if __name__ == "__main__":
    n, bad, touched = verify(*sys.argv[1:4])
    print(f"{n - len({b[0] for b in bad})} of {n} activities stored exactly; {len(touched)} other activities changed")
    for c, k, want, got in bad:
        print(f"  {c} {k}: gave {want}, P6 has {got}")
    for t in touched[:20]:
        print("  changed but not in the import:", *t)
    d = durations(*sys.argv[1:3])
    if d:
        print(f"note: P6 changed the original duration of {len(d)} activities. Check their planned dates against the calendar; duration % shifts with them.")
        for c, x, y in d[:10]:
            print(f"  {c}: {x:g} -> {y:g} days")
    sys.exit(bool(bad or touched))
