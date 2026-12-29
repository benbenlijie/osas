"""macOS sandbox-exec 测试隔离。Linux 继续使用 bubblewrap，不替换原有路径。"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

SANDBOX_EXEC = "/usr/bin/sandbox-exec"


def available():
    return (
        sys.platform == "darwin"
        and os.path.isfile(SANDBOX_EXEC)
        and os.access(SANDBOX_EXEC, os.X_OK)
    )


def _quote(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def profile(work, tmp, *, network=False, read_extra=(), exec_allow=None):
    work = str(Path(work).resolve())
    tmp = str(Path(tmp).resolve())
    rules = ["(version 1)", "(allow default)"]
    if not network:
        rules.append("(deny network*)")
    rules += [
        "(deny file-write*)",
        f"(allow file-write* (subpath {_quote(tmp)}) (literal \"/dev/null\"))",
    ]
    if exec_allow:
        allowed = " ".join(f"(literal {_quote(path)})" for path in exec_allow)
        rules += ["(deny process-exec)", f"(allow process-exec {allowed})"]
    home = str(Path.home().resolve())
    rules.append(
        "(deny file-read* "
        f"(subpath {_quote(home)}) (subpath \"/Volumes\") (subpath \"/private/tmp\") "
        f"(subpath {_quote('/private/tmp/osas815-' + str(os.getuid()))}))"
    )
    rules.append('(allow file-read-metadata (literal "/private/tmp"))')
    reads = [tmp, work, *(str(Path(path).resolve()) for path in read_extra)]
    rules.append(
        "(allow file-read* " + " ".join(f"(subpath {_quote(path)})" for path in reads) + ")"
    )
    return "\n".join(rules)


def run_python(work, script, args, *, timeout, read_extra=(), env_extra=None, capture=False,
               cpu=8, fsize=2 * 1024 * 1024, nproc=1):
    """Run one Python test process in a private temp dir with no network or snapshot writes."""
    work = Path(work).resolve(strict=True)
    py = sys.executable
    with tempfile.TemporaryDirectory(prefix="osas-mac-", dir="/private/tmp") as tmp:
        tmp_path = Path(tmp).resolve()
        extra = [*read_extra, sys.prefix, sys.base_prefix]
        allow = (py, os.path.realpath(py))
        rules = profile(work, tmp_path, read_extra=extra, exec_allow=allow)
        env = {
            "PATH": "/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "OSAS_WORK": str(work),
            "OSAS_TMP": str(tmp_path),
        }
        if env_extra:
            env.update(env_extra)
        limits = (
            "import resource as _osas_resource\n"
            "for _osas_k,_osas_v in ("
            f"(_osas_resource.RLIMIT_CPU,{cpu}),"
            f"(_osas_resource.RLIMIT_FSIZE,{fsize}),"
            "(_osas_resource.RLIMIT_CORE,0),"
            f"(_osas_resource.RLIMIT_NPROC,{nproc})):\n"
            "    try:_osas_resource.setrlimit(_osas_k,(_osas_v,_osas_v))\n"
            "    except (ValueError,OSError):pass\n"
        )
        result = subprocess.run(
            [SANDBOX_EXEC, "-p", rules, py, "-ISB", "-c", limits + script, *args],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            shell=False,
            timeout=timeout,
        )
        return result.returncode, (result.stdout or b"")
