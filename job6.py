"""Standalone one-shot worker. Deploy only behind a trusted, restricted launcher.

The request carries no script text, paths, arguments or model content. The operator
supplies the private recipe and independently reviewed, self-contained programs.
"""

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time


def require(condition):
    if not condition:
        raise ValueError("作业预设或回执不匹配")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def directory(value):
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_dir())
    st = path.stat()
    require(st.st_uid == os.getuid() and not st.st_mode & 0o077)
    return path


def read_file(value, limit=32768, private=True):
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file())
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        st = os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid())
        require(not st.st_mode & (0o077 if private else 0o022))
        data = stream.read(limit + 1)
        require(0 < len(data) <= limit)
        return data


def freeze(path, slot, recipe_sha):
    raw = read_file(path)
    require(sha(raw) == recipe_sha)
    cfg = json.loads(raw, object_pairs_hook=unique)
    require(set(cfg) == {"slot", "outputRoot", "run", "runSha", "verify", "verifySha", "seconds"})
    require(re.fullmatch("[0-9a-f]{32}", slot) and cfg["slot"] == slot)
    require(type(cfg["seconds"]) is int and 1 <= cfg["seconds"] <= 120)
    programs = {}
    for role in ("run", "verify"):
        data = read_file(cfg[role], 131072)
        require(sha(data) == cfg[role + "Sha"])
        programs[role] = data
    require(programs["run"] != programs["verify"])
    return directory(cfg["outputRoot"]), cfg["seconds"], programs


def run(recipe, req):
    require(set(req) == {"slot", "recipeSha", "ticket", "deadline"})
    require(re.fullmatch("[0-9a-f]{64}", req["ticket"]))
    root, seconds, programs = freeze(recipe, req["slot"], req["recipeSha"])
    deadline = req["deadline"]
    require(type(deadline) in (float, int) and math.isfinite(deadline) and time.time() < deadline)
    until = time.monotonic() + seconds
    # Persistent, exclusive claim: never unlock or retry an existing slot.
    work = root / req["slot"]
    work.mkdir(mode=0o700)
    directory(work)
    with (work / "request.json").open("x") as stream:
        json.dump(req, stream)
        stream.flush()
        os.fsync(stream.fileno())
    for folder in (root, work):
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    # Execute the already matched bytes, not a path reopened after checking it.
    result = None
    for program in programs.values():
        left = min(until - time.monotonic(), deadline - time.time())
        require(left > 0)
        subprocess.run(
            [sys.executable, "-I", "-B", "-"],
            input=program,
            cwd=directory(work),
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(work), "TMPDIR": str(work)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=left,
        )
        current = sha(read_file(directory(work) / "result.json", 1048576))
        require(result is None or result == current)
        result = current
    require(time.time() < deadline and time.monotonic() < until)
    return dict(**req, resultSha=result, verified=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(len(sys.argv) == 2)
        payload = sys.stdin.buffer.read(1025)
        require(len(payload) <= 1024)
        print(json.dumps(run(sys.argv[1], json.loads(payload, object_pairs_hook=unique))))
    except Exception:
        raise SystemExit("未取得已核验回执；核对原槽位，不重发。")
