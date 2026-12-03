"""Drift guard for the agents' ffmpeg examples (`scripts/agent_vs_knaif/local_fewshot_ffmpeg.yaml`).

The few-shot comparison gives each agent the commands knaif runs for the examples its prompt
shows. That file is generated from a dry run of each example's plan; if the skill's commands or
its prompt examples change, the file must be generated again, or the agents would be shown
commands knaif no longer runs. Needs ffprobe (the dry run inspects the clip), hence it lives
with the ffmpeg skill's tests. Plan: docs/plans/2026-12-03-local-agents-fewshot.md.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[4]
HERE = REPO / "scripts" / "agent_vs_knaif"


def _load(name: str):
    sys.path.insert(0, str(HERE))
    try:
        spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(HERE))


def test_generated_ffmpeg_examples_match_a_fresh_dry_run():
    lf = _load("local_fewshot")
    committed = yaml.safe_load(lf.FFMPEG_FILE.read_text(encoding="utf-8"))["examples"]
    fresh = [
        {"request": ex["request"], **lf.ffmpeg_rendering(ex)}
        for ex in lf.needed()["ffmpeg"]
        if lf.kind(ex) == "task"
    ]
    assert committed == fresh, (
        "local_fewshot_ffmpeg.yaml is stale: run "
        "`uv run --no-sync python scripts/agent_vs_knaif/local_fewshot.py --generate`"
    )
