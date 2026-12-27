"""Isolated execution of one run.

DockerSandbox is the supported boundary. ProcessSandbox runs only the built-in templates
in a child process, for development on machines without Docker, and refuses anything else.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any, Protocol

from replicalab.core.config import ROOT, get_settings
from replicalab.planning.config import Limits

RUNNER = ROOT / "runner" / "replicalab_runner.py"
LOG_LIMIT = 400_000
LineHandler = Callable[[str, str], None]


@dataclass
class RunSpec:
    name: str
    seed: int
    image: str
    input_dir: Path
    output_dir: Path
    limits: Limits
    trusted: bool  # True only for the built-in templates


@dataclass
class RunResult:
    exit_code: int | None
    reason: str  # ok, error, timeout, memory, disk, cancelled, unavailable
    message: str
    stdout: str
    stderr: str
    usage: dict[str, Any] = field(default_factory=dict)


class Sandbox(Protocol):
    isolation: str

    def probe(self, image: str) -> tuple[bool, str]: ...
    def describe(self, image: str) -> dict[str, Any]: ...
    def run(
        self, spec: RunSpec, on_line: LineHandler, cancelled: Callable[[], bool]
    ) -> RunResult: ...
    def cleanup(self, worker: str) -> None: ...
    def remove_tree(self, path: Path, image: str) -> None: ...


class _Capture:
    """Reads a stream in a thread, keeps a bounded copy and passes lines on."""

    def __init__(self, stream: IO[bytes], name: str, on_line: LineHandler) -> None:
        self.parts: list[str] = []
        self.size = 0
        self.dropped = 0
        self._thread = threading.Thread(
            target=self._read, args=(stream, name, on_line), daemon=True
        )
        self._thread.start()

    def _read(self, stream: IO[bytes], name: str, on_line: LineHandler) -> None:
        while raw := stream.readline(8192):
            text = raw.decode("utf-8", errors="replace").replace("\x00", "")
            if self.size < LOG_LIMIT:
                self.parts.append(text)
                self.size += len(text)
            else:
                self.dropped += len(text)
            on_line(name, text.rstrip("\n"))

    def text(self) -> str:
        self._thread.join(timeout=5)
        tail = f"\n[{self.dropped} more characters were not kept]" if self.dropped else ""
        return "".join(self.parts) + tail


def tree_size(path: Path) -> int:
    total = 0
    for base, _, names in os.walk(path, followlinks=False):
        for n in names:
            try:
                total += os.lstat(os.path.join(base, n)).st_size
            except OSError:
                continue
    return total


def _supervise(
    process: subprocess.Popen[bytes],
    spec: RunSpec,
    on_line: LineHandler,
    cancelled: Callable[[], bool],
    kill: Callable[[], None],
) -> RunResult:
    assert process.stdout and process.stderr
    usage: dict[str, Any] = {}

    def watch(stream: str, line: str) -> None:
        if stream == "stdout" and line.startswith("@@usage "):
            try:
                usage.update(json.loads(line.removeprefix("@@usage ")))
            except (ValueError, TypeError, RecursionError):
                pass
            return
        on_line(stream, line)

    out = _Capture(process.stdout, "stdout", watch)
    err = _Capture(process.stderr, "stderr", watch)
    started = time.monotonic()
    disk = spec.limits.disk_mb * 1024 * 1024
    reason, message = "ok", ""
    while True:
        try:
            process.wait(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            pass
        if cancelled():
            reason, message = "cancelled", "Cancelled by a project member."
        elif time.monotonic() - started > spec.limits.timeout_seconds:
            reason = "timeout"
            message = f"Stopped after the limit of {spec.limits.timeout_seconds} seconds."
        elif tree_size(spec.output_dir) > disk:
            reason = "disk"
            message = f"Stopped because the output passed the limit of {spec.limits.disk_mb} MB."
        if reason != "ok":
            kill()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            break
    wall = time.monotonic() - started
    stdout, stderr = out.text(), err.text()
    if reason == "ok" and tree_size(spec.output_dir) > disk:
        reason = "disk"
        message = f"The output is larger than the limit of {spec.limits.disk_mb} MB."
    if reason == "ok" and process.returncode != 0:
        reason = "error"
        told = [ln for ln in stderr.splitlines() if ln.startswith("@@failure ")]
        last = [ln for ln in stderr.splitlines() if ln.strip()]
        message = (
            told[-1].removeprefix("@@failure ") if told
            else last[-1][:500] if last
            else f"The run ended with exit code {process.returncode}."
        )  # fmt: skip
    ceiling = wall * spec.limits.cpus
    cpu = usage.get("cpu_seconds")
    # The sandbox reports its own CPU time, so the figure is capped at what was possible.
    measured = isinstance(cpu, int | float) and 0 <= cpu < 1e12
    peak = usage.get("peak_memory_mb")
    peak = peak if isinstance(peak, int | float) and 0 <= peak < 1e9 else None
    return RunResult(
        process.returncode,
        reason,
        message,
        stdout,
        stderr,
        {
            "wall_seconds": round(wall, 3),
            "cpu_seconds": round(min(float(cpu), ceiling) if measured else ceiling, 3),  # type: ignore[arg-type]
            "cpu_source": "reported by the run" if measured else "upper bound from wall time",
            "peak_memory_mb": peak,
            "output_bytes": tree_size(spec.output_dir),
        },
    )


class DockerSandbox:
    isolation = "docker"

    def __init__(self, worker: str) -> None:
        self.binary = get_settings().docker_binary
        self.worker = worker

    def _docker(self, *args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.binary, *args], capture_output=True, text=True, timeout=timeout, check=False
        )

    def probe(self, image: str) -> tuple[bool, str]:
        try:
            if self._docker("info", "--format", "{{.ServerVersion}}").returncode:
                return False, "Docker is installed but its engine is not running."
            if self._docker("image", "inspect", image).returncode:
                return False, f"The sandbox image {image} has not been built. See the README."
        except FileNotFoundError:
            return False, "Docker is not installed on the worker."
        except subprocess.TimeoutExpired:
            return False, "Docker does not answer."
        return True, ""

    def describe(self, image: str) -> dict[str, Any]:
        digest = self._docker("image", "inspect", "--format", "{{.Id}}", image).stdout.strip()
        version = self._docker("info", "--format", "{{.ServerVersion}}").stdout.strip()
        return {
            "isolation": self.isolation,
            "image": image,
            "image_digest": digest,
            "engine": f"Docker {version}",
        }

    def command(self, spec: RunSpec) -> list[str]:
        lim = spec.limits
        tmp = min(lim.disk_mb, max(64, lim.memory_mb // 2))
        threads = str(max(1, int(lim.cpus)))
        env = {
            "HOME": "/tmp", "TMPDIR": "/tmp", "PYTHONHASHSEED": "0", "REPLICALAB_CPUS": threads,
            "OMP_NUM_THREADS": threads, "OPENBLAS_NUM_THREADS": threads,
        }  # fmt: skip
        return [
            self.binary, "run", "--name", spec.name, "--pull", "never", "--init",
            "--label", f"replicalab.worker={self.worker}",
            "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--user", "65534:65534",
            "--cpus", str(lim.cpus), "--memory", f"{lim.memory_mb}m",
            "--memory-swap", f"{lim.memory_mb}m", "--pids-limit", str(lim.pids),
            "--ulimit", f"fsize={lim.disk_mb * 1024 * 1024}", "--ulimit", "core=0",
            "--ulimit", "nofile=1024",
            "--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size={tmp}m",
            "--mount", f"type=bind,src={spec.input_dir},dst=/work/input,readonly",
            "--mount", f"type=bind,src={spec.output_dir},dst=/work/output",
            "--log-driver", "none",
            *(x for k, v in env.items() for x in ("--env", f"{k}={v}")),
            spec.image, str(spec.seed),
        ]  # fmt: skip

    def run(self, spec: RunSpec, on_line: LineHandler, cancelled: Callable[[], bool]) -> RunResult:
        os.chmod(spec.output_dir, 0o777)
        self._docker("rm", "-f", spec.name)
        process = subprocess.Popen(
            self.command(spec),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
        )
        try:
            result = _supervise(
                process, spec, on_line, cancelled, lambda: void(self._docker("kill", spec.name))
            )
            if result.reason == "error":
                state = self._docker("inspect", "--format", "{{.State.OOMKilled}}", spec.name)
                if state.stdout.strip() == "true" or result.exit_code == 137:
                    result.reason = "memory"
                    result.message = f"Stopped at the memory limit of {spec.limits.memory_mb} MB."
                elif result.exit_code == 125:
                    result.reason = "unavailable"
            return result
        finally:
            self._docker("rm", "-f", spec.name)

    def cleanup(self, worker: str) -> None:
        """Remove containers a crashed worker with this name left behind."""
        try:
            found = self._docker("ps", "-aq", "--filter", f"label=replicalab.worker={worker}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return  # The heartbeat reports the reason, so the worker is shown as not ready.
        for container in found.stdout.split():
            self._docker("rm", "-f", container)

    def remove_tree(self, path: Path, image: str) -> None:
        try:
            shutil.rmtree(path)
        except PermissionError:
            # Folders made by the sandbox user can only be emptied by that user.
            self._docker(
                "run", "--rm", "--network", "none", "--user", "65534:65534", "--pull", "never",
                "--mount", f"type=bind,src={path},dst=/target", "--entrypoint", "python3", image,
                "-c", "import shutil,pathlib\nfor p in pathlib.Path('/target').rglob('*'):\n"
                " p.is_dir() and not p.is_symlink() and shutil.rmtree(p, ignore_errors=True)",
            )  # fmt: skip
            shutil.rmtree(path, ignore_errors=True)


def void(_: object) -> None:
    return None


class ProcessSandbox:
    isolation = "process"

    def __init__(self, worker: str) -> None:
        self.worker = worker

    def probe(self, image: str) -> tuple[bool, str]:
        if image == get_settings().torch_runner_image:
            try:
                import torch  # type: ignore[import-not-found]  # noqa: F401
            except ImportError:
                return False, "PyTorch is not installed. Use the Docker sandbox for this run."
        return True, ""

    def describe(self, image: str) -> dict[str, Any]:
        return {"isolation": self.isolation, "image": "", "image_digest": "", "engine": "none"}

    def run(self, spec: RunSpec, on_line: LineHandler, cancelled: Callable[[], bool]) -> RunResult:
        if not spec.trusted:
            return RunResult(None, "unavailable", "Repository code runs only in the Docker sandbox.",
                             "", "")  # fmt: skip
        lim = spec.limits

        def restrict() -> None:
            import resource

            os.setsid()
            cpu = int(lim.timeout_seconds * max(1.0, lim.cpus)) + 5
            size = lim.disk_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
            resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        threads = str(max(1, int(lim.cpus)))
        env = {
            "PATH": "/usr/bin:/bin", "HOME": str(spec.output_dir.parent), "LANG": "C.UTF-8",
            "TMPDIR": str(spec.output_dir.parent), "PYTHONHASHSEED": "0",
            "REPLICALAB_INPUT": str(spec.input_dir), "REPLICALAB_OUTPUT": str(spec.output_dir),
            "REPLICALAB_CPUS": threads, "OMP_NUM_THREADS": threads,
            "OPENBLAS_NUM_THREADS": threads,
        }  # fmt: skip
        process = subprocess.Popen(
            [sys.executable, "-B", "-s", str(RUNNER), str(spec.seed)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            env=env, cwd=spec.output_dir.parent, preexec_fn=restrict,  # noqa: PLW1509
        )  # fmt: skip

        def kill() -> None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        return _supervise(process, spec, on_line, cancelled, kill)

    def cleanup(self, worker: str) -> None:
        return None

    def remove_tree(self, path: Path, image: str) -> None:
        shutil.rmtree(path, ignore_errors=True)


def make_sandbox(worker: str) -> Sandbox:
    return DockerSandbox(worker) if get_settings().sandbox == "docker" else ProcessSandbox(worker)
