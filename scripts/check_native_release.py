"""Verify a Git revision in a clean cloud/Linux work area with an isolated venv."""
import argparse
import io
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory


def run(args, cwd, timeout=60):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, timeout=timeout, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD", help="Local Git revision")
    parser.add_argument("--wheelhouse", type=Path, help="Optional verified local wheels, no network")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parent.parent
    sha = subprocess.check_output(["git", "rev-parse", "--verify", args.ref + "^{commit}"], cwd=repo, text=True).strip()
    payload = subprocess.check_output(["git", "archive", "--format=tar", sha], cwd=repo)
    with TemporaryDirectory(prefix="enterpriseiq-native-release-") as parent:
        root = Path(parent)
        checkout = root / "release"
        checkout.mkdir()
        with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
            archive.extractall(checkout, filter="data")
        venv = root / "venv"
        run([sys.executable, "-m", "venv", venv], checkout)
        python = venv / "bin" / "python"
        wheels = [] if args.wheelhouse is None else [
            "--no-index", "--find-links", str(args.wheelhouse.resolve(strict=True))
        ]
        run([python, "-m", "pip", "install", "--disable-pip-version-check",
             "--retries", "3", *wheels, "-r", "requirements-lock.txt"], checkout, timeout=300)
        run([python, "-m", "pip", "check"], checkout)
        run([python, "-m", "scripts.init_local_state", root / "synthetic-state"], checkout)
        run([python, "-m", "scripts.recovery_drill", "--api"], checkout)
        run([python, "-m", "scripts.staging_smoke", "--admission"], checkout)
        assert not list((checkout / "data" / "processed").glob("*.db"))
        print("Verified native package", sha[:12], f"with Python {sys.version.split()[0]}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"Release rehearsal timed out after {exc.timeout}s: {exc.cmd}") from exc
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Release rehearsal command failed ({exc.returncode}): {exc.cmd}") from exc
