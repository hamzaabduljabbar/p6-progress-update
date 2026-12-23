"""Tables out of a PDF: a P6 schedule printout or a subcontractor's return, read from the words' positions and the drawn grid.

Not OCR and not guessing: a cell is the text printed inside its box. A date cut off by a narrow column is returned as printed
("21-Aug-2") so the date reader refuses it. Scanned pages have no text and are refused; the written-report route handles those.
"""
import re
from collections import Counter

DATE = re.compile(r"(\d{1,2}-[A-Za-z]{3}|[A-Za-z]{3}-\d{1,2})-(\d{1,4})$")


class Unreadable(Exception):
    pass


def _merge(xs, gap=5):
    out = []
    for x in sorted(xs):
        if not out or x - out[-1] > gap:
            out.append(x)
    return out


def _words(page):
    """Words with P6's fake bold removed: it strikes each letter again almost on top of the first.
    The shift is well under half a letter, which keeps real doubles such as the ll in Stellar."""
    from pdfplumber.utils import extract_words
    seen, keep = {}, []
    for c in page.chars:
        gx, gy = int(c["x0"] // 1.5), int(c["top"] // 1.5)
        near = [q for i in (-1, 0, 1) for j in (-1, 0, 1) for q in seen.get((c["text"], gx + i, gy + j), ())]
        tol = 0.5 * (c["x1"] - c["x0"])
        if any(abs(q[0] - c["x0"]) < tol and abs(q[1] - c["top"]) < 1.2 for q in near):
            continue
        seen.setdefault((c["text"], gx, gy), []).append((c["x0"], c["top"]))
        keep.append(c)
    return extract_words(keep, x_tolerance=1.5, y_tolerance=2)


def _columns(page, words):
    """Header row and its column edges. The header is the first line holding 'Activity ID' or a similar pair of known names."""
    lines = {}
    for w in words:
        lines.setdefault(round(w["top"]), []).append(w)
    for top in sorted(lines):
        text = " ".join(w["text"] for w in sorted(lines[top], key=lambda w: w["x0"])).lower()
        if ("activity id" in text or "activity name" in text or "description" in text or "work item" in text) and re.search(
                r"start|finish|complete|duration|remaining|%", text):
            break
    else:
        return None
    vert = Counter()
    for o in list(page.lines) + list(page.rects):
        if o["x1"] - o["x0"] < 1.5 and o["bottom"] > top + 8:
            vert[round(o["x0"], 1)] += o["bottom"] - o["top"]
    body = page.height - top
    edges = _merge([x for x, tall in vert.items() if tall > body * 0.25])
    hwords = [w for w in words if top - 2 <= w["top"] <= top + 14]
    if len(edges) < 2:  # no drawn grid: a column starts where its heading starts
        firsts = sorted((w for w in hwords if abs(w["top"] - top) < 2), key=lambda w: w["x0"])
        edges = [firsts[0]["x0"] - 3] + [b["x0"] - 3 for a, b in zip(firsts, firsts[1:]) if b["x0"] - a["x1"] > 8]
    edges = [min(edges[0], min(w["x0"] for w in hwords) - 3)] + [e for e in edges[1:]] + [page.width]
    cols = []
    for a, b in zip(edges, edges[1:]):
        inside = sorted((w for w in hwords if a <= (w["x0"] + w["x1"]) / 2 < b), key=lambda w: (round(w["top"]), w["x0"]))
        head = " ".join(w["text"] for w in inside)
        if cols and (not head or b - a < 16):  # P6's coloured WBS stripes split the first column: not real columns
            cols[-1] = (cols[-1][0], b, f"{cols[-1][2]} {head}".strip())
        else:
            cols.append((a, b, head))
    bottom = max((w["bottom"] for w in hwords if w["top"] < top + 9), default=top + 14)
    return cols, bottom


def _is(head, *names):
    return any(n in head.lower() for n in names)


def table(path):
    """-> headers, rows (with 'Area' and 'Ref' columns added), notes about the file."""
    import pdfplumber
    heads, out, notes, data_date, empty, clipped = None, [], [], None, [], 0
    with pdfplumber.open(path) as pdf:
        stack = []
        for pn, raw in enumerate(pdf.pages, 1):
            page = raw
            words = _words(page)
            if len(words) < 5:
                empty.append(pn)
                continue
            m = re.search(r"Data Date:\s*(\S+)", " ".join(w["text"] for w in words))
            data_date = data_date or (m and m.group(1))
            found = _columns(page, words)
            if not found:
                continue
            cols, y0 = found
            # stop before the Gantt chart: its heading is months, not a field name
            keep = [i for i, c in enumerate(cols) if _is(c[2], "activity", "name", "description", "item", "dur", "start", "finish", "float", "%",
                                                          "complete", "status", "remain", "area", "location", "comment", "note", "remark", "id", "days", "date")]
            if not keep:
                continue
            cols = cols[keep[0]:keep[-1] + 1]
            if heads is None:
                heads = [c[2] for c in cols]
            elif [c[2] for c in cols] != heads:
                raise Unreadable(f"page {pn}: its columns differ from page 1")
            right = cols[-1][1]
            idc = next((i for i, c in enumerate(cols) if _is(c[2], "id")), None)
            rules = _merge([o["top"] for o in list(page.lines) + list(page.rects) if o["bottom"] - o["top"] < 1.5 and o["top"] > y0 - 6
                            and o["x1"] - o["x0"] > 8 and o["x0"] < right], 3)
            foot = max(rules) if len(rules) > 3 else page.height
            body = [w for w in words if w["top"] > y0 - 1 and w["bottom"] < foot + 3 and w["x0"] < right - 1]
            bands = {}
            for w in body:
                mid = (w["top"] + w["bottom"]) / 2
                k = sum(r < mid for r in rules) if len(rules) > 3 else round(w["top"])
                bands.setdefault(k, []).append(w)
            n = 0
            for k in sorted(bands):
                ws = sorted(bands[k], key=lambda w: (round(w["top"]), w["x0"]))
                cells = [[] for _ in cols]
                for w in ws:
                    c = next((i for i, (a, b, _) in enumerate(cols) if a <= (w["x0"] + w["x1"]) / 2 < b), None)
                    if c is not None:
                        cells[c].append(w)
                txt = [" ".join(w["text"] for w in c) for c in cells]
                for i, t in enumerate(txt):  # bar labels run over into the last column before the chart
                    if t and _is(cols[i][2], "float") and not re.match(r"-?[\d.,]+[a-z]?$", t):
                        txt[i] = ""
                filled = [i for i, t in enumerate(txt) if t]
                n += 1
                others = [i for i in filled if i not in (idc, (idc or 0) + 1)]
                nums = [i for i in filled if _is(cols[i][2], "dur", "remain", "%")]
                if idc is not None and (not others or (nums and not any(re.match(r"-?[\d.,]+[a-z%]?$", txt[i]) for i in nums))):  # a WBS band: a heading with no values
                    x, title = ws[0]["x0"], " ".join(w["text"] for w in ws)
                    while stack and stack[-1][0] >= x - 1:
                        stack.pop()
                    stack.append((x, title))
                    continue
                area = " > ".join(t for _, t in stack)
                out.append(txt + [area, f"p{pn} line {n}"])
        width = Counter(len(DATE.search(t).group(2)) for r in out for t in r[:-2] if DATE.search(t))
    if not out:
        raise Unreadable("no text: this PDF is a scan" if empty else "no table with an activity column and progress columns")
    if empty:
        notes.append(f"pages {empty} have no text (scanned) and were not read")
    full = max(width) if width else 0
    for r in out:  # a year shorter than the others was cut off by the column edge
        for i, t in enumerate(r[:-2]):
            m = DATE.search(t)
            if m and len(m.group(2)) < full:
                r[i], clipped = f"{t}[cut off]", clipped + 1
    if clipped:
        notes.append(f"{clipped} dates are cut off by a narrow column")
    return heads + ["Area", "Ref"], out, {"notes": notes, "data_date": data_date}


if __name__ == "__main__":
    import sys
    h, rows, info = table(sys.argv[1])
    print(h, len(rows), info)
    for r in rows[:int(sys.argv[2]) if len(sys.argv) > 2 else 12]:
        print(r)
