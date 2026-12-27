"""A run can write anything into its output files. The lab must stay calm and keep what is usable."""

import json
import shutil

import pytest

from replicalab.execution.sandbox import RunResult
from replicalab.execution.worker import WorkerProcess

GOOD = "row,fold,y_true,y_pred\n" + "\n".join(f"{i},0,{i % 2},{i % 2}" for i in range(20))


class Scripted:
    """Stands in for Docker and "writes" the given files."""

    isolation = "docker"

    def __init__(self, files, lines=()):
        self.files, self.lines = files, lines

    def probe(self, image):
        return True, ""

    def describe(self, image):
        return {"isolation": "docker", "image": image, "image_digest": "x", "engine": "test"}

    def cleanup(self, worker):
        pass

    def remove_tree(self, path, image):
        shutil.rmtree(path, ignore_errors=True)

    def run(self, spec, on_line, cancelled):
        for line in self.lines:
            on_line("stdout", line)
        for name, text in self.files.items():
            (spec.output_dir / name).write_text(text)
        return RunResult(0, "ok", "", "", "", {})


def with_(**files):
    return {"predictions.csv": GOOD} | {k.replace("__", "."): v for k, v in files.items()}


@pytest.mark.parametrize(("written", "lines"), [
    (with_(), ['@@progress {"x": NaN, "phase": "a"}', "@@progress [1]", "@@progress {"]),
    (with_(metrics__json='{"metrics": [1, 2]}'), []),
    (with_(metrics__json='{"metrics": "x", "features": 5}'), []),
    (with_(metrics__json='{"metrics": {"a\\u0000": 1}, "classes": ["\\u0000"]}'), []),
    (with_(metrics__json='{"metrics": {"accuracy": 1' + "0" * 400 + "}}"), []),
    (with_(metrics__json="[" * 100_000 + "]" * 100_000), []),
    (with_(environment__json='{"packages": [1]}'), []),
    (with_(environment__json="[]"), []),
    (with_(curves__csv="fold,step,name,value\n0,99999999999999999999999,a,1\n0,1,b\x00c,1\n"), []),
    (with_(curves__csv="fold,step,name,value\n0,1.5,a,1\n"), []),
    (with_(split__json='[{"train": ["a"], "test": [99999]}]'), []),
    (with_(split__json='{"a": 1}'), []),
    (with_(split__json='[{"train": null, "test": [[1]]}]'), []),
    ({"predictions.csv": "row,fold,y_true,y_pred\n1,,0,0\n2,,1,1\n"}, []),
    ({"predictions.csv": "a,b\n1,2\n"}, []),
    ({"predictions.csv": ""}, []),
])  # fmt: skip
def test_malformed_output_never_breaks_the_lab(lab, written, lines):
    data, protocol = lab.ready(), lab.protocol()
    e = lab.experiment(data["id"])
    lab.ok("POST", f"/experiments/{e['id']}/approve",
           json={"protocol_id": protocol["id"], "accept_cost": True})  # fmt: skip
    WorkerProcess("w", sandbox=Scripted(written, lines)).run_until_idle(50)
    done = lab.ok("GET", f"/experiments/{e['id']}")
    assert "internal error" not in done["state_reason"].lower()
    assert done["state"] == "COMPLETED" and done["outcome"]
    assert done["outcome"] != "REPRODUCED"  # Nonsense is never a success.
    json.dumps(done, allow_nan=False)
