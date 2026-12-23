"""The whole workflow on example/, run through the command line exactly as SKILL.md says.   py tests/example.py [outdir]"""
import json, os, shutil, subprocess, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
S, E = os.path.join(ROOT, "scripts"), os.path.join(ROOT, "example")
out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else tempfile.mkdtemp()
sys.path.insert(0, S)
import verify, xer


def py(script, *args, ok=True):
    r = subprocess.run([sys.executable, os.path.join(S, script), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    return r.stdout + r.stderr


py("read_text.py", os.path.join(E, "site-report.txt"), "--out", out)
shutil.copy(os.path.join(E, "site-report-claims.csv"), out)
py("claims.py", os.path.join(out, "site-report.txt"), os.path.join(out, "site-report-claims.csv"))
base = ["--xer", os.path.join(E, "last-update.xer"), "--data-date", "2026-06-30", "--reports", os.path.join(E, "subcontractor-return.xlsx"), os.path.join(out, "site-report-checked.csv")]


def run(name, *more):
    d = os.path.join(out, name)
    print(name, "|", py("update.py", *base, "--out", d, *more).strip().splitlines()[-1])
    return d, json.load(open(os.path.join(d, "result.json"), encoding="utf-8"))


d1, r1 = run("run-1")
for q in r1["questions"]:
    print("  ?", q["impact"], q["key"], "|", q["question"][:140])
print("  updated:", sorted(r1["applied"]))
assert sorted(r1["applied"]) == ["VA-30", "VA-50", "VC-10", "VC-20"]
ans = json.load(open(os.path.join(E, "answers.json"), encoding="utf-8"))
assert {q["key"] for q in ans["questions"]} == {q["key"] for q in r1["questions"]}, "example/answers.json doesn't match the questions asked"
d2, r2 = run("run-2", "--answers", os.path.join(E, "answers.json"))
print("  updated:", sorted(r2["applied"]), "| left:", [q["question"] for q in r2["questions"]])
assert not r2["questions"] and {"VA-40", "VB-20", "VB-30", "VB-40"} <= set(r2["applied"])
n, bad, touched = verify.verify(os.path.join(E, "last-update.xer"), os.path.join(d2, "import-into-p6.xer"), os.path.join(d2, "result.json"))
assert not bad and not touched, (bad, touched)
assert str(xer.Schedule(os.path.join(d2, "import-into-p6.xer")).data_date)[:10] == "2026-06-30"
# a misquoted report and last month's answers must both stop
fake = os.path.join(out, "fake-claims.csv")
open(fake, "w", encoding="utf-8").write(open(os.path.join(E, "site-report-claims.csv"), encoding="utf-8").read().replace("80%", "95%").replace(",80,", ",95,"))
assert "REFUSED" in py("claims.py", os.path.join(out, "site-report.txt"), fake, ok=False)
old = os.path.join(out, "old-answers.json")
json.dump({**ans, "date": "2026-05-31"}, open(old, "w"))
py("update.py", *base, "--out", os.path.join(out, "bad"), "--answers", old, ok=False)
print(f"PASS: {n} activities in the P6 file, nothing else changed; a misquote and an old answers file were refused")
