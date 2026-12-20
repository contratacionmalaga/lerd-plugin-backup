"""Encrypted block-level deduplication, backed by the local restic CLI."""
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

from boundaries import child_env, prepare

SUFFIX = ".lerd-snapshot"
STORE = "lerd-restic"


@contextlib.contextmanager
def process(folder, key, command):
    binary = shutil.which("restic")
    if not binary:
        raise ValueError("Install restic >= 0.17 to use incremental backups.")
    repo = folder / STORE
    if repo.is_symlink():
        raise ValueError("Select a real restic directory.")
    if repo.exists() and any(p.is_symlink() for p in repo.rglob("*")):
        raise ValueError("Restic repository contains symlinks.")
    env = child_env()
    r, w = os.pipe()
    with os.fdopen(w, "wb") as fd:
        fd.write(key + b"\n")
    args = [binary, "--repo", str(repo), "--password-file", f"/dev/fd/{r}", "--no-cache", *command]
    with os.fdopen(r, "rb"):
        child = sp.Popen(args, pass_fds=(r,), env=env, stdout=sp.PIPE)
    try:
        yield child.stdout
        while child.stdout.read(1024 * 1024):
            pass
        if child.wait():
            raise ValueError("Restic failed. Check the repository, passphrase and available space.")
    finally:
        if child.poll() is None:
            child.kill()
        child.stdout.close()
        child.wait()


def create(dest, plans, work, key):
    # Restic commits a snapshot only if the tar producer exits successfully.
    if not (dest.parent / STORE / "config").exists():
        with process(dest.parent, key, ["init"]):
            pass
    (work / "plans.json").write_text(json.dumps(plans))
    command = ["--json", "backup", "--stdin-from-command", "--stdin-filename", "lerd.tar",
               "--", sys.executable, "-B", str(Path(__file__).resolve()), str(work)]
    summary = {}
    with process(dest.parent, key, command) as output:
        for line in output:
            msg = json.loads(line)
            if msg.get("message_type") == "summary":
                summary = msg
    snapshot = summary.get("snapshot_id", "")
    if not re.fullmatch("[a-f0-9]{64}", snapshot):
        raise ValueError("Restic did not return a snapshot ID.")
    marker = dest.with_suffix("").with_suffix("").with_suffix(SUFFIX)
    with marker.open("x") as f:
        json.dump({"snapshot": snapshot, "added": summary.get("data_added_packed", 0)}, f)
    print("Snapshot:", marker)
    return marker


def restore(marker, key):
    if marker.stat().st_size > 1024:
        raise ValueError("Invalid snapshot marker.")
    snapshot = json.loads(marker.read_text())["snapshot"]
    if not re.fullmatch("[a-f0-9]{64}", snapshot):
        raise ValueError("Invalid snapshot ID.")
    return process(marker.parent, key, ["dump", snapshot, "/lerd.tar"])


if __name__ == "__main__":
    import backup
    prepare()
    work = Path(sys.argv[1])
    output = sys.stdout.buffer
    with contextlib.redirect_stdout(sys.stderr):
        backup.write_archive(output, json.loads((work / "plans.json").read_text()), work, raw=True)
        output.flush()
