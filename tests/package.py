"""dist/p6-progress-update.zip: only the files a user needs, then the example run from a fresh copy.   py tests/package.py"""
import glob, os, subprocess, sys, tempfile, zipfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
NAME = "p6-progress-update"
os.chdir(ROOT)
files = ["SKILL.md", "README.md", "LEARN.md", "LICENSE", "requirements.txt", ".gitignore"] + sorted(
    f for p in ("scripts/*.py", "scripts/*.html", "tests/*.py", "example/*") for f in glob.glob(p))
os.makedirs("dist", exist_ok=True)
z = f"dist/{NAME}.zip"
with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as fh:
    for f in files:
        fh.write(f, f"{NAME}/{f.replace(os.sep, '/')}")
t = tempfile.mkdtemp(prefix="fresh copy ")
zipfile.ZipFile(z).extractall(t)
r = subprocess.run([sys.executable, os.path.join(t, NAME, "tests", "example.py"), os.path.join(t, "job")], cwd=t, capture_output=True, text=True)
print(r.stdout[-300:], r.stderr[-1500:])
print(len(files), "files,", os.path.getsize(z) // 1024, "KB ->", z)
sys.exit(r.returncode)
