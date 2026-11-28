"""One-step local setup (Windows / macOS / Linux): python setup_local.py

Creates .venv, installs requirements, runs the tests, and checks that YouTube transcripts are reachable
from this machine. Safe to run again.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(*cmd, check=True):
    print("$", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), cwd=ROOT, check=check)


def main():
    if sys.version_info < (3, 10):
        sys.exit(f"Python 3.10+ required, found {sys.version.split()[0]}. Install from python.org")
    if not PY.exists():
        run(sys.executable, "-m", "venv", VENV)
    run(PY, "-m", "pip", "install", "-q", "--upgrade", "pip")
    run(PY, "-m", "pip", "install", "-q", "-r", "requirements.txt")
    run(PY, "-m", "unittest", "discover", "-s", "tests")
    print("\nChecking YouTube transcript access from this machine ...", flush=True)
    cache = ROOT / "data/cache"; cache.mkdir(parents=True, exist_ok=True)
    r = run(PY, "-m", "yt_dlp", "--skip-download", "--write-auto-subs", "--sub-langs", "en", "--sub-format", "json3",
            "-o", str(cache / "setupcheck.%(ext)s"), "https://www.youtube.com/watch?v=xxFpHWEi6UE", check=False)
    ok = any(cache.glob("setupcheck*.json3"))
    print("\nYouTube transcripts: OK" if ok else "\nYouTube transcripts: FAILED (see the error above)")
    print(f"Next: {PY} -m coachbot pilot")


if __name__ == "__main__":
    main()
