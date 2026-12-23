"""Check the statements Claude took from a written report before any of them counts as progress.

  py scripts/claims.py job/report.txt job/report-claims.csv        ->  job/report-checked.csv  (give that to update.py --reports)

claims.csv columns: ref, quote, work, area, id, kind, start, finish, pct, days_left
  kind = done | started | progress | planned | unclear.   Dates YYYY-MM-DD. Leave a value empty unless the quote states it.

A claim is refused if its quote isn't in the report word for word, or if a number or date isn't in the quote. Wording that isn't a
status ("essentially complete", "in June") is passed on as a question. Work listed under a "next period" heading can't be claimed as done. Lines that sound like progress but have no claim are listed.
"""
import csv
import os
import re
import sys
from collections import Counter
from datetime import datetime

COLS = ["ref", "quote", "work", "area", "id", "kind", "start", "finish", "pct", "days_left"]
OUT = ["Activity ID", "Area", "Work item", "Progress", "Started", "Completed", "Remaining days", "Unclear", "Quote", "Ref"]
KINDS = ("done", "started", "progress", "planned", "unclear")
VAGUE = r"\b(essentially|substantially|nearly|almost|mostly|virtually|largely|practically|generally)\b"
FUTURE = r"\b(will|to (?:be|commence|start|begin)|shall|scheduled|planned|expected|anticipated|target(?:ed)?|tentatively|upcoming|next (?:week|month)|not yet|should|before)\b"
DONE = r"\b(complete[ds]?|completion|completing|finished|done|installed|placed|poured|set|erected|delivered|approved|received|removed|closed|filed|submitted|issued|signed|awarded|tested|energi[sz]ed|backfilled|excavated|paved|demolished)\b"
BEGUN = r"\b(commenc\w*|start\w*|began|begun|initiat\w*|mobili[sz]\w*|underway|in progress|continu\w*|ongoing|progress\w*)\b"
LOOKS = re.compile(r"\d+(?:\.\d+)?\s*(?:%|percent)|\b(?:has|have|had) been\b.{0,40}" + DONE + r"|\b(?:is|are|was|were)\b(?: \w+){0,3} " + DONE
                   + r"|\b(?:commenced|initiated|began|completed)\b", re.I)
PCT = r"\d+(?:\.\d+)?\s*(?:%|percent)"
DATED = r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{1,2}[\s-]+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
COMMON = set("the a an of and for to in on at work works installation install area phase no number building".split())
ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def flat(s):
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\u2010-\u2015\ufffd]", "-", s)
    return re.sub(r"\s+", " ", re.sub(r"(\w)-\s+(\w)", r"\1-\2", s)).strip().lower()


def load(path):
    out = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\[p(\d+) l(\d+)( ocr)?\] (.*)", line.rstrip("\n"))
        if m:
            out.append((int(m.group(1)), int(m.group(2)), bool(m.group(3)), m.group(4)))
    return out


def numbers(q):
    q = q.lower()
    got = {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", q)}
    for t, o in re.findall(r"\b(" + "|".join(TENS) + r")(?:[- ](" + "|".join(ONES) + r"))?\b", q):
        got.add(float(TENS[t] + ONES.get(o, 0)))
    got |= {float(v) for w, v in ONES.items() if re.search(rf"\b{w}\b", q)}
    return got | ({50.0} if re.search(r"\bhalf\b", q) else set())


def has_date(q, d):
    """The quote gives the day, not just the month: 'July 17', '17 July 2017', '7/17/17', '2017-07-17'."""
    q, mon = q.lower(), MONTHS[d.month - 1]
    day = rf"0?{d.day}(?:st|nd|rd|th)?"
    if d.strftime("%Y-%m-%d") in q or re.search(rf"\b{mon}[a-z]*\.?\s+{day}\b(?!\d)", q) or re.search(rf"\b{day}[\s-]+(?:of\s+)?{mon}", q):
        years = re.findall(r"\b(?:19|20)\d\d\b", q)
        return not years or str(d.year) in years
    return bool(re.search(rf"\b(?:0?{d.month}[/.-]{day}|{day}[/.-]0?{d.month})[/.-](?:{d.year}|{d.year % 100:02d})\b", q))


NEXT = re.compile(r"\b(next|following|coming) (?:reporting )?(?:period|weeks?|months?|day)\b|\blook[- ]?ahead\b|\b(?:planned|upcoming|anticipated|forecast|scheduled|future|proposed) (?:work|works|activit\w+|progress|tasks)\b"
                  r"|\b(?:work|works|activit\w+|tasks) (?:planned|scheduled|anticipated|upcoming)\b", re.I)
NOW = re.compile(r"\b(?:current|this|past|previous|last|reporting) (?:progress|period|weeks?|months?|status)\b|\b(?:work|works|activit\w+|progress|tasks) (?:completed|performed|to date|achieved|this|done|in progress)\b|\bcompleted (?:work|works|activit\w+)\b", re.I)
BULLET = re.compile(r"^\s*(?:[\u2022\u25aa\u25cf\u27a2\u2713\u2714\u25ba\uf0b7\uf0a7\uf0d8*>-]|o\s)\s*")


def shape(t):
    """'Roof 1' and 'Roof 5' have the same shape: headings of one kind."""
    return re.sub(r"\d+\w?\b|\b[a-z]$", "#", flat(t).rstrip(":"))


def sections(lines):
    """For every line: the 'next period' heading it sits under, or ''. Runs on until a heading about this period or a new numbered or
    capitals heading. Running page headers don't end it. Going on too long only costs a question; stopping early could import planned work."""
    pages = {}
    for p, _, _, t in lines:
        pages.setdefault(flat(t), set()).add(p)
    out, head = [], ""
    for p, _, _, t in lines:
        short = len(t) <= 90 and len(t.split()) <= 12 and not BULLET.match(t) and not re.search(r"[.,;]$", t.strip())
        running = len(pages[flat(t)]) > 2
        if short and not running:
            major = re.match(r"\d+(?:\.\d+)*\.?\s+[A-Z]", t) or (t.upper() == t and len(re.findall(r"[A-Z]", t)) > 5)
            if NEXT.search(t):
                head = t.strip()
            elif NOW.search(t) or major:
                head = ""
        out.append(head)
    return out


def place(lines, q, page, line=None):
    """Index of the line the quote starts on: the occurrence nearest the claim's own line reference."""
    idx = [k for k, x in enumerate(lines) if page in (None, x[0])]
    text = lambda j, n: flat(" ".join(lines[k][3] for k in idx[j:j + n]))  # noqa: E731
    hits = [j for j in range(len(idx)) if text(j, 25).count(q) > text(j + 1, 24).count(q)]
    if not hits:
        return idx[0] if idx else 0, 0
    best = min(hits, key=lambda j: abs(lines[idx[j]][1] - line)) if line else hits[-1]
    return idx[best], len(hits)


def heading(lines, at, area):
    """The nearest heading above the quote of the same kind as the claimed area ('Roof 5' when the claim says 'Roof 1'), or None if there's none."""
    a = flat(area).rstrip(":")
    if not a or not any(flat(x[3]).rstrip(":") == a for x in lines):
        return None
    k = shape(area)
    return next((lines[j][3].strip().rstrip(":") for j in range(at, -1, -1) if shape(lines[j][3]) == k), "")


def where(lines, at, used):
    """'p2 l14' of the line the quote starts on, unique per claim so each one gets its own question."""
    ref = f"p{lines[at][0]} l{lines[at][1]}"
    used[ref] = used.get(ref, 0) + 1
    return ref if used[ref] == 1 else f"{ref} #{used[ref]}"


def check(text_path, claims_path):
    lines = load(text_path)
    whole = {p: flat(" ".join(t for q, _, _, t in lines if q == p)) for p in {x[0] for x in lines}}
    everything = " ".join(whole[p] for p in sorted(whole))
    ocr = {p for p, _, o, _ in lines if o}
    with open(claims_path, encoding="utf-8-sig", newline="") as fh:
        claims = list(csv.DictReader(fh))
    bad, rows, planned, quotes, used = [], [], 0, [], {}
    future, taken = sections(lines), set()
    often = Counter(flat(BULLET.sub("", x[3])) for x in lines)
    for n, c in enumerate(claims, 2):
        c = {k: (c.get(k) or "").strip() for k in COLS}
        q = flat(c["quote"])
        page = re.match(r"p(\d+)", c["ref"])
        fail = lambda why: bad.append(f"claims row {n}: {why}  <{c['quote'][:70]}>")  # noqa: E731,B023
        if c["kind"] not in KINDS:
            fail(f"kind '{c['kind']}' isn't one of {', '.join(KINDS)}")
            continue
        if len(q) < 12 or not (q in whole.get(int(page.group(1)) if page else -1, "") or q in everything):
            fail("the quote isn't in the report word for word")
            continue
        if page and int(page.group(1)) in whole and q not in whole[int(page.group(1))]:
            fail(f"the quote isn't on {c['ref'].split()[0]}")
            continue
        if not c["work"]:
            fail("no work described")
            continue
        words = {w for w in re.findall(r"[a-z0-9]+", flat(c["work"])) if len(w) > 2} - COMMON
        stem = lambda w: w[:5]  # noqa: E731
        if words and not {stem(w) for w in words} & {stem(w) for w in re.findall(r"[a-z0-9]+", q)}:
            fail(f"the quote doesn't mention '{c['work']}'")
            continue
        if c["id"] and flat(c["id"]) not in q:
            fail(f"ID '{c['id']}' isn't in the quote. Leave it empty; the matching step finds the activity")
            continue
        if c["pct"] and len(re.findall(PCT, q)) > 1:
            fail("the quote has more than one %, so it can't show which belongs to this work. Quote only this work's part")
            continue
        line = re.search(r"\bl(\d+)", c["ref"])
        at, times = place(lines, q, int(page.group(1)) if page else None, int(line.group(1)) if line else None)
        if times > 1 and not line:
            fail(f"the quote is on that page {times} times. Give the line too, like 'p2 l14'")
            continue
        if future[at] and c["kind"] in ("done", "started", "progress"):
            fail(f"it's under '{future[at]}', so it's planned work. Use kind planned")
            continue
        under = heading(lines, at, c["area"])
        if under is not None and flat(under) != flat(c["area"]).rstrip(":") and flat(c["area"]).rstrip(":") not in q:
            fail(f"the area is '{c['area']}', but the quote is under '{under or 'no such heading'}'")
            continue
        quotes.append(q)
        taken.add(at)
        if c["kind"] == "planned":
            planned += 1
            continue
        why, nums, vals = [], numbers(q), {}
        for k in ("start", "finish"):
            if c[k]:
                try:
                    d = datetime.strptime(c[k], "%Y-%m-%d")
                except ValueError:
                    fail(f"{k} '{c[k]}' isn't YYYY-MM-DD")
                    break
                if not has_date(q, d):
                    fail(f"{k} {c[k]} isn't stated in the quote")
                    break
                vals[k] = c[k]
        else:
            for k in ("pct", "days_left"):
                if c[k]:
                    try:
                        x = float(c[k].rstrip("%"))
                    except ValueError:
                        fail(f"{k} '{c[k]}' isn't a number")
                        break
                    if x not in nums and not (k == "pct" and x == 100 and c["kind"] == "done"):
                        fail(f"{k} {c[k]} isn't stated in the quote")
                        break
                    vals[k] = f"{x:g}"
            else:
                if c["kind"] == "done" and not re.search(DONE, q):
                    fail("marked done, but the quote doesn't say so")
                    continue
                if {"start", "finish"} & set(vals) and len(re.findall(DATED, q)) > 1 + ({"start", "finish"} <= set(vals)):
                    why.append("the quote has more than one date")
                if c["kind"] in ("done", "started", "progress") and re.search(r"\bnot\b|\bno\b(?!\.| later)", q):
                    why.append("the wording has a 'not' or 'no' in it")
                if c["kind"] == "done":
                    if re.search(VAGUE, q):
                        why.append(f"'{re.search(VAGUE, q).group(0)}' isn't a finish")
                    elif re.search(FUTURE, q):
                        why.append(f"'{re.search(FUTURE, q).group(0)}' may mean it hasn't happened yet")
                    elif "finish" not in vals:
                        why.append("reported finished, no finish date")
                if c["kind"] == "started" and "start" not in vals:
                    why.append("reported started, no start date")
                if c["kind"] == "progress" and not {"pct", "days_left"} & set(vals):
                    why.append("work reported under way, no % or days left")
                if c["kind"] == "unclear":
                    why.append("the wording doesn't give a clear status")
                if page and int(page.group(1)) in ocr:
                    why.append("read from a scan, please confirm")
                rows.append([c["id"], c["area"], c["work"], vals.get("pct", ""), vals.get("start", ""), vals.get("finish", ""), vals.get("days_left", ""),
                             "; ".join(why), c["quote"], where(lines, at, used)])
                if future[at]:
                    rows[-1][7] += f"; it's under '{future[at]}'"
    # sentences that sound like progress and that no claim quotes
    missed, seen = [], {}
    for p in whole:
        for sent in set(re.split(r"(?<=[.;:])\s+", whole[p])):
            seen[sent] = seen.get(sent, 0) + 1
    for p in sorted(whole):
        for s in re.split(r"(?<=[.;:])\s+", whole[p]):
            if LOOKS.search(s) and len(s) > 25 and seen.get(s, 0) < 3 and not re.search(FUTURE, s) and not any(q in s or s in q or len(set(q.split()) & set(s.split())) > 0.6 * len(set(s.split())) for q in quotes):
                missed.append(f"p{p}: {s[:150]}")
    # bullets such as "New insulation installed" have no verb for LOOKS to find
    for k, ((p, i, _, t), nxt) in enumerate(zip(lines, future)):
        s = flat(BULLET.sub("", t))
        if BULLET.match(t) and not nxt and len(s) > 12 and re.search(DONE, s) and not re.search(FUTURE, s) and k not in taken \
                and (often[s] > 1 or not any(q in s or s in q for q in quotes)) \
                and not any(s in m for m in missed):
            missed.append(f"p{p} l{i}: {s[:150]}")
    return rows, bad, planned, missed


def main():
    sys.stdout.reconfigure(errors="replace")  # a Windows console can't print every character a report holds
    text, claims = sys.argv[1:3]
    rows, bad, planned, missed = check(text, claims)
    print(f"{len(rows)} claims pass ({sum(bool(r[7]) for r in rows)} as questions), {planned} planned work ignored, {len(bad)} refused")
    for b in bad:
        print("  REFUSED", b)
    print(f"{len(missed)} sentences sound like progress but have no claim:")
    for m in missed:
        print("  ", m)
    if bad:
        sys.exit("Fix or delete the refused claims, then run again. Nothing was written.")
    dst = re.sub(r"(-claims)?\.csv$", "-checked.csv", claims)
    with open(dst, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(OUT)
        w.writerows(rows)
    print(dst)


if __name__ == "__main__":
    main()
