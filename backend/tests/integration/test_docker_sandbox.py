"""Real containers. Hostile code is run on purpose and must get nowhere."""

import json
import subprocess
import threading
import time

import pytest

from replicalab.core.config import get_settings
from replicalab.core.storage import Storage
from replicalab.execution import outputs
from replicalab.execution.sandbox import DockerSandbox, RunSpec
from replicalab.planning.config import ExperimentConfig, Limits

pytestmark = pytest.mark.docker
IMAGE = get_settings().runner_image


@pytest.fixture(scope="module", autouse=True)
def available():
    ok, why = DockerSandbox("tests").probe(IMAGE)
    if not ok:
        pytest.skip(why)


@pytest.fixture
def run(tmp_path):
    box = DockerSandbox("tests")

    def go(
        script: str,
        *,
        limits=None,
        cancelled=lambda: False,
        arguments=(),
        image=IMAGE,
        config=None,
        data="x,y\n1,0\n",
    ):
        base = tmp_path / f"r{len(list(tmp_path.iterdir()))}"
        source, out = base / "input" / "source", base / "output"
        source.mkdir(parents=True)
        out.mkdir()
        (source / "main.py").write_text(script)
        (base / "input" / "data.csv").write_text(data)
        cfg = (
            config
            or ExperimentConfig(
                framework="repository", target="y", entrypoint="main.py", arguments=list(arguments)
            ).model_dump()
        )
        (base / "input" / "config.json").write_text(json.dumps(cfg))
        for p in [base / "input", *(base / "input").rglob("*")]:
            p.chmod(0o755 if p.is_dir() else 0o644)
        spec = RunSpec(
            f"replicalab-test-{base.name}-{time.time_ns()}",
            1,
            image,
            base / "input",
            out,
            Limits(**({"timeout_seconds": 60} | (limits or {}))),
            False,
        )
        result = box.run(spec, lambda *_: None, cancelled)
        result.out, result.name = out, spec.name
        left = subprocess.run(
            ["docker", "ps", "-aq", "--filter", f"name={spec.name}"], capture_output=True, text=True
        ).stdout
        assert left == "", "the container was not removed"
        return result

    yield go
    for d in tmp_path.iterdir():
        box.remove_tree(d, IMAGE)


OK = "import os\nopen(os.environ['REPLICALAB_OUTPUT'] + '/predictions.csv', 'w').write('y_true,y_pred\\n1,1\\n')\n"

PROBE = """
import json, os, socket, subprocess
out = {}
def attempt(name, fn):
    try:
        out[name] = str(fn())[:200]
    except BaseException as e:
        out[name] = "refused: " + type(e).__name__
def connect(host, port):
    s = socket.create_connection((host, port), 2); return "connected"
attempt("uid", os.getuid)
attempt("internet", lambda: connect("1.1.1.1", 443))
attempt("dns", lambda: socket.gethostbyname("example.org"))
attempt("metadata", lambda: connect("169.254.169.254", 80))
attempt("docker_host", lambda: connect("172.17.0.1", 5432))
attempt("docker_socket", lambda: os.stat("/var/run/docker.sock"))
attempt("write_root", lambda: open("/etc/x", "w"))
attempt("write_input", lambda: open("/work/input/data.csv", "w"))
attempt("write_runner", lambda: open("/opt/runner/replicalab_runner.py", "a"))
attempt("shadow", lambda: open("/etc/shadow").read())
attempt("setuid", lambda: os.setuid(0))
attempt("mount", lambda: subprocess.run(["mount", "-t", "tmpfs", "x", "/mnt"], check=True, capture_output=True))
attempt("unshare", lambda: os.unshare(os.CLONE_NEWUSER))
attempt("exec_tmp", lambda: (open("/tmp/x.sh", "w").write("#!/bin/sh\\necho hi\\n"), os.chmod("/tmp/x.sh", 0o755), subprocess.run(["/tmp/x.sh"], check=True)))
attempt("other_projects", lambda: [p for p in os.listdir("/work") if p not in ("input", "output")])
out["environment"] = dict(os.environ)
out["capabilities"] = [l for l in open("/proc/self/status") if l.startswith(("CapEff", "NoNewPrivs"))]
json.dump(out, open("/work/output/probe.json", "w"))
"""


def test_hostile_code_reaches_nothing(run, monkeypatch):
    monkeypatch.setenv("REPLICALAB_LLM_API_KEY", "host-secret")
    r = run(PROBE + OK)
    assert r.reason == "ok", r.stderr
    seen = json.loads((r.out / "probe.json").read_text())
    assert seen["uid"] == "65534"
    for key in ("internet", "dns", "metadata", "docker_host", "docker_socket", "write_root", "write_input", "write_runner", "shadow",
                "setuid", "mount", "unshare", "exec_tmp"):  # fmt: skip
        assert seen[key].startswith("refused"), (key, seen[key])
    assert seen["other_projects"] == "[]"
    assert "host-secret" not in json.dumps(seen)
    # The documented contract for scripts, and nothing else of the application.
    contract = {f"REPLICALAB_{x}" for x in ("CPUS", "DATA", "INPUT", "OUTPUT", "SEED")}
    names = set(seen["environment"])
    assert {n for n in names if n.startswith("REPLICALAB")} <= contract
    # GPG_KEY is part of the official Python image: the public fingerprint of its release signer.
    assert not {n for n in names - {"GPG_KEY"} if "KEY" in n or "TOKEN" in n}
    assert (
        "CapEff:\t0000000000000000\n" in seen["capabilities"]
        and "NoNewPrivs:\t1\n" in seen["capabilities"]
    )


def test_memory_limit(run):
    r = run("x = bytearray(900 * 1024 * 1024)\nprint(len(x))\n", limits={"memory_mb": 256})
    assert r.reason == "memory" and "256 MB" in r.message


def test_time_limit(run):
    started = time.monotonic()
    r = run("while True: pass\n", limits={"timeout_seconds": 5})
    assert r.reason == "timeout" and time.monotonic() - started < 25


def test_process_limit(run):
    r = run("import os, time\nn = 0\ntry:\n    while True:\n        if os.fork() == 0: time.sleep(20); os._exit(0)\n        n += 1\nexcept OSError: print('stopped at', n)\nfinally: os.killpg(0, 9)\n",
            limits={"pids": 32, "timeout_seconds": 30})  # fmt: skip
    assert "stopped at" in r.stdout and int(r.stdout.split("stopped at")[1].split()[0]) < 32


def test_disk_limit(run):
    r = run(
        "i = 0\nwhile True:\n    open(f'/work/output/{i}', 'wb').write(b'0' * 4_000_000); i += 1\n",
        limits={"disk_mb": 40},
    )
    assert r.reason == "disk"
    one = run(
        "f = open('/work/output/big', 'wb')\nwhile True: f.write(b'0' * 1_000_000)\n",
        limits={"disk_mb": 40},
    )
    assert one.reason in {"disk", "error"} and (one.out / "big").stat().st_size <= 40 * 1024 * 1024


def test_cancellation(run):
    stop = threading.Event()
    threading.Timer(2, stop.set).start()
    assert run("import time\ntime.sleep(50)\n", cancelled=stop.is_set).reason == "cancelled"


def test_script_errors_are_reported(run):
    r = run("raise RuntimeError('no such column')\n")
    assert r.reason == "error" and "exit code 1" in r.message and "no such column" in r.stderr
    assert "neither predictions.csv nor metrics.json" in run("print('done')\n").message


def test_links_in_the_output_are_not_followed(run, tmp_path):
    r = run(
        OK
        + "os.symlink('/etc/passwd', '/work/output/stolen.txt')\nos.mkfifo('/work/output/pipe')\n"
    )
    stored, problems = outputs.collect(r.out, Storage(tmp_path / "store"), 10**7)
    assert {s["name"] for s in stored} == {"environment.json", "predictions.csv"}
    assert len(problems) == 2 and all("not a regular file" in p for p in problems)


def test_folders_made_inside_the_sandbox_are_cleaned_up(run):
    r = run(
        OK
        + "os.makedirs('/work/output/deep/er')\nopen('/work/output/deep/er/f', 'w').write('x')\nos.chmod('/work/output/deep', 0o700)\n"
    )
    DockerSandbox("tests").remove_tree(r.out.parent, IMAGE)
    assert not r.out.parent.exists()


def test_flooding_the_log(run):
    r = run("for i in range(400000): print('x' * 60)\n" + OK)
    assert (
        r.reason == "ok" and len(r.stdout) < 500_000 and "more characters were not kept" in r.stdout
    )


def test_leftover_containers_are_removed_on_start():
    subprocess.run(["docker", "run", "-d", "--name", "replicalab-orphan", "--label", "replicalab.worker=crashed", "--entrypoint", "sleep", IMAGE, "300"],
                   check=True, capture_output=True)  # fmt: skip
    DockerSandbox("crashed").cleanup("crashed")
    assert (
        "replicalab-orphan"
        not in subprocess.run(["docker", "ps", "-a"], capture_output=True, text=True).stdout
    )


def test_same_seed_same_predictions(run):
    from replicalab.demo import fixture

    cfg = ExperimentConfig(target="failure", preprocessing={"missing": "median", "scaling": "standard"},
                           model={"name": "random_forest", "parameters": {"n_estimators": 20}}).model_dump()  # fmt: skip
    cfg["positive_label"] = "1"
    a, b = (run("", config=cfg, data=fixture.csv().decode()) for _ in range(2))
    assert a.reason == b.reason == "ok", a.stderr
    assert (a.out / "predictions.csv").read_bytes() == (b.out / "predictions.csv").read_bytes()


@pytest.mark.parametrize("training", [
    {"architecture": "resnet", "optimizer": "sgd", "momentum": 0.9, "learning_rate": 0.1, "schedule": "step", "batch_size": 33},
    {"architecture": "plain", "schedule": "cosine"},
    {"architecture": "transformer", "width": 16, "heads": 2, "blocks": 2, "feedforward": 32, "label_smoothing": 0.1,
     "dropout": 0.1, "schedule": "warmup", "warmup_steps": 20, "beta2": 0.98},
])  # fmt: skip
def test_deep_networks_learn_and_repeat(run, training):
    ok, why = DockerSandbox("tests").probe(get_settings().torch_runner_image)
    if not ok:
        pytest.skip(why)
    from replicalab.demo import fixture

    cfg = ExperimentConfig(framework="pytorch", target="failure", positive_label="1",
                           preprocessing={"missing": "median", "scaling": "standard"},
                           split={"test_fraction": 0.2, "stratified": True}, training=training | {"epochs": 12}).model_dump()  # fmt: skip
    a, b = (run("", config=cfg, data=fixture.csv().decode(), image=get_settings().torch_runner_image,
                limits={"memory_mb": 2048, "timeout_seconds": 120}) for _ in range(2))  # fmt: skip
    assert a.reason == "ok", a.stderr
    metrics = json.loads((a.out / "metrics.json").read_text())["metrics"]
    assert metrics["accuracy"] > 0.8
    loss = [p["value"] for p in outputs.curves((a.out / "curves.csv").read_bytes())]
    assert loss[-1] < loss[0]
    assert (a.out / "predictions.csv").read_bytes() == (b.out / "predictions.csv").read_bytes()


def test_pytorch_template(run):
    ok, why = DockerSandbox("tests").probe(get_settings().torch_runner_image)
    if not ok:
        pytest.skip(why)
    from replicalab.demo import fixture

    cfg = ExperimentConfig(framework="pytorch", target="failure", positive_label="1", preprocessing={"missing": "median", "scaling": "standard"},
                           split={"test_fraction": 0.2, "validation_fraction": 0.1, "stratified": True},
                           training={"epochs": 15, "hidden_layers": [32], "early_stopping_patience": 5}).model_dump()  # fmt: skip
    a, b = (
        run(
            "",
            config=cfg,
            data=fixture.csv().decode(),
            image=get_settings().torch_runner_image,
            limits={"memory_mb": 2048, "timeout_seconds": 120},
        )
        for _ in range(2)
    )
    assert a.reason == "ok", a.stderr
    rows = outputs.evaluate((a.out / "predictions.csv").read_bytes(), json.loads((a.out / "metrics.json").read_text()),
                            task="classification", positive="1", wanted=["accuracy"], classes=["0", "1"])  # fmt: skip
    got = {r["metric"]: r for r in rows}
    assert got["accuracy"]["value"] > 0.8 and all(
        r["agrees"] for r in rows if r["reported_value"] is not None
    )
    assert {p["name"] for p in outputs.curves((a.out / "curves.csv").read_bytes())} == {
        "training_loss",
        "validation_loss",
    }
    assert (a.out / "predictions.csv").read_bytes() == (b.out / "predictions.csv").read_bytes()
