"""隔离执行环境（进程级）。

这里做的是"诚实的进程级隔离"，不是容器级安全沙箱：
- 独立工作目录，只放入本次任务授权的数据副本；
- 子进程禁用网络（socket 层拦截）；
- CPU 时间 / 地址空间 / 输出文件大小设上限；
- 超时强制终止；
- 脚本、标准输出、标准错误、结果全部落盘，形成审计轨迹。

生产环境应替换为容器（Docker / gVisor / Firecracker）或托管沙箱，
只需替换 run_script()，上层契约不变。
"""

from __future__ import annotations

import os
import site
import subprocess
import sys
import textwrap
import time
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GUARD_DIR = Path(os.environ.get("FIN_RUNS_DIR", PROJECT_ROOT / "data" / "runs")) / "_guard"

NETGUARD = '''
"""沙箱启动钩子：禁网 + 固定临时目录。"""
import os
import socket
import tempfile

_tmp = os.environ.get("FIN_SANDBOX_TMP")
if _tmp:
    try:
        os.makedirs(_tmp, exist_ok=True)
        tempfile.tempdir = _tmp
    except Exception:
        pass


def _deny(*args, **kwargs):
    raise PermissionError("沙箱禁止网络访问：分析任务不应联网")


socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
try:
    import ssl

    ssl.SSLContext.wrap_socket = _deny
except Exception:
    pass
'''

# 资源上限在子进程里设，而不是父进程的 preexec_fn。
# preexec_fn 在多线程进程里是死锁源（FastAPI 的同步端点就跑在线程池里），
# 而子进程此刻还是单线程、尚未 import 重库，设 rlimit 最安全。
BOOTSTRAP = '''
import os
import resource
import runpy
import sys


def _limit(name, soft, hard=None):
    try:
        resource.setrlimit(getattr(resource, name), (soft, hard or soft))
    except Exception:
        pass


_cpu = int(os.environ.get("FIN_SANDBOX_CPU", "120"))
_limit("RLIMIT_CPU", _cpu, _cpu + 5)
_limit("RLIMIT_FSIZE", 64 * 1024 * 1024)
_limit("RLIMIT_NPROC", 96)
# RLIMIT_AS 只在 Linux 真正生效：macOS 不允许把地址空间上限压到当前用量以下，
# setrlimit 会抛 ValueError，被 _limit 吞掉。内存上限在 mac 上是「尽力而为」。
_limit("RLIMIT_AS", int(os.environ.get("FIN_SANDBOX_MEM_MB", "3072")) * 1024 * 1024)

sys.path.insert(0, {guard!r})
import netguard  # noqa: F401  禁网在此生效

runpy.run_path({script!r}, run_name="__main__")
'''


@dataclass
class SandboxResult:
    ok: bool
    returncode: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False


def ensure_guard() -> Path:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    target = GUARD_DIR / "netguard.py"
    if not target.exists() or target.read_text(encoding="utf-8") != NETGUARD:
        target.write_text(NETGUARD, encoding="utf-8")
    return GUARD_DIR


def _child_paths() -> list[str]:
    """子进程需要能找到的额外路径：项目根 + 父进程的用户级包目录。"""
    paths = [str(PROJECT_ROOT)]
    try:
        user_site = site.getusersitepackages()
        if user_site and os.path.isdir(user_site):
            paths.append(user_site)
    except Exception:
        pass
    for p in site.getsitepackages() if hasattr(site, "getsitepackages") else []:
        if p and os.path.isdir(p) and p not in paths:
            paths.append(p)
    return paths


def run_script(
    script: str,
    workdir: Path,
    *,
    timeout: int = 120,
    mem_mb: int = 3072,
    env_extra: dict | None = None,
) -> SandboxResult:
    """在隔离目录里执行一段 Python 脚本。"""
    # 必须绝对路径：子进程的 cwd 已经切到 workdir，相对路径会被拼成 workdir/workdir/...
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    guard = ensure_guard()

    script_path = workdir / "analysis.py"
    script_path.write_text(textwrap.dedent(script), encoding="utf-8")
    boot_path = workdir / "_bootstrap.py"
    boot_path.write_text(BOOTSTRAP.format(guard=str(guard), script=str(script_path)), encoding="utf-8")

    sandbox_tmp = workdir / "_tmp"
    sandbox_tmp.mkdir(exist_ok=True)

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(workdir),
        "LANG": "en_US.UTF-8",
        "PYTHONPATH": os.pathsep.join([str(guard)] + _child_paths()),
        "PYTHONDONTWRITEBYTECODE": "1",
        "FIN_SANDBOX_TMP": str(sandbox_tmp),
        "FIN_SANDBOX_CPU": str(max(timeout, 30)),
        "FIN_SANDBOX_MEM_MB": str(mem_mb),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
    }
    if env_extra:
        env.update({k: str(v) for k, v in env_extra.items()})

    t0 = time.perf_counter()
    timed_out = False
    try:
        proc = subprocess.run(
            [sys.executable, str(boot_path)],
            cwd=str(workdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        rc, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = -1
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        err += f"\n[沙箱] 超过 {timeout}s 未完成，已终止。"
    duration = int((time.perf_counter() - t0) * 1000)

    (workdir / "stdout.log").write_text(out or "", encoding="utf-8")
    (workdir / "stderr.log").write_text(err or "", encoding="utf-8")
    return SandboxResult(
        ok=(rc == 0), returncode=rc, stdout=out or "", stderr=err or "", duration_ms=duration, timed_out=timed_out
    )
