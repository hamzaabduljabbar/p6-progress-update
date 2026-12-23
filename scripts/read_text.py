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
            text = p.extract_text(layout=False) or ""
            if len(text.strip()) > 40:
                out.append((n, "text", text.splitlines()))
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
