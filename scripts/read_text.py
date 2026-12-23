"""Written report (PDF, DOCX, TXT) -> numbered text Claude reads and quotes from.

  py scripts/read_text.py report.pdf --out job/        ->  job/report.txt, lines tagged [p2 l14]

Pages with no text are scans: they go through Tesseract if it's installed and are tagged [p2 l14 ocr].
"""
import argparse
import os
import shutil
import subprocess
import tempfile


def tesseract():
    return shutil.which("tesseract") or next((p for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",) if os.path.exists(p)), None)


def page_lines(page):
    """Text lines in reading order. In a drawn table, a row whose cells run over several lines is read cell by cell: read straight across,
    the contractor's name in the left column ends up in the middle of the work described on the right."""
    page = page.dedupe_chars()  # fake bold strikes every letter twice
    rows, last = [], 0.0
    for t in sorted(page.find_tables(), key=lambda t: t.bbox[1]):
        for r in t.rows:
            cells = [c for c in r.cells if c]
            if len(cells) > 1 and r.bbox[1] >= last - 1:
                rows.append((r.bbox, cells))
                last = r.bbox[3]
    if not rows:
        return (page.extract_text() or "").splitlines()
    out, top = [], page.bbox[1]

    def between(a, b):
        if b - a > 1:
            out.extend((page.filter(lambda o: o["object_type"] == "char" and a <= (o["top"] + o["bottom"]) / 2 < b).extract_text() or "").splitlines())

    for box, cells in rows:
        between(top, box[1])
        mid = lambda o, c: c[0] <= (o["x0"] + o["x1"]) / 2 < c[2] and c[1] <= (o["top"] + o["bottom"]) / 2 < c[3]  # noqa: E731
        inrow = page.filter(lambda o: o["object_type"] == "char" and box[1] <= (o["top"] + o["bottom"]) / 2 < box[3])
        got = [(inrow.filter(lambda o, c=c: mid(o, c)).extract_text() or "").splitlines() for c in cells]
        # letters outside every cell must not disappear: read such a row straight across
        if sum(any(mid(o, c) for c in cells) for o in inrow.chars) < len(inrow.chars) or max(map(len, got)) < 2:
            between(box[1], box[3])
        else:
            for g in got:
                out.extend(g)
        top = max(top, box[3])
    between(top, page.bbox[3] + 1)
    return out


def pages(path):
    """-> [(page number, 'text' | 'ocr' | 'unread', [lines])]"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        import docx
        d = docx.Document(path)
        rows = [p.text for p in d.paragraphs] + [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
        return [(1, "text", rows)]
    if ext in (".txt", ".md", ".eml"):
        return [(1, "text", open(path, encoding="utf-8", errors="replace").read().splitlines())]
    import pdfplumber
    out, exe = [], tesseract()
    with pdfplumber.open(path) as pdf:
        for n, p in enumerate(pdf.pages, 1):
            text = page_lines(p)
            if len("".join(text).strip()) > 40:
                out.append((n, "text", text))
            elif exe and p.images:
                with tempfile.TemporaryDirectory() as t:
                    f = os.path.join(t, "p.png")
                    p.to_image(resolution=200).save(f)
                    r = subprocess.run([exe, f, "-", "--psm", "4"], capture_output=True, text=True, encoding="utf-8", errors="replace")
                out.append((n, "ocr", r.stdout.splitlines()))
            else:
                out.append((n, "unread" if p.images else "text", []))
    return out


def write(path, out):
    os.makedirs(out, exist_ok=True)
    dst = os.path.join(out, os.path.splitext(os.path.basename(path))[0] + ".txt")
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(f"# {os.path.basename(path)}\n")
        for n, how, lines in pages(path):
            if how == "unread":
                fh.write(f"[p{n} unread] scanned page and no OCR available\n")
            for i, s in enumerate(lines, 1):
                if s.strip():
                    tag, line = " ocr" if how == "ocr" else "", " ".join(s.split())
                    fh.write(f"[p{n} l{i}{tag}] {line}\n")
    return dst


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(write(a.report, a.out))
