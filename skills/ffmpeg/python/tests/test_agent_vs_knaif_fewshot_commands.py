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

import pytest
import yaml

REPO = Path(__file__).resolve().parents[4]
HERE = REPO / "scripts" / "agent_vs_knaif"

pytestmark = pytest.mark.skipif(
    not (REPO / "sandbox" / "fixtures" / "ffmpeg" / "clip.mp4").exists(),
    reason="needs generated fixtures (just eval-fixtures ffmpeg)",
)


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


def test_a_plan_that_previews_then_asks_shows_the_preview_and_what_runs_after_yes():
    # knaif makes a preview, then asks before converting everything; a dry run has no one to ask,
    # so the example shows the preview command and the commands a "yes" runs.
    lf = _load("local_fewshot")
    example = {
        "request": "Make clip1.mp4 and clip2.mp4 suitable for WhatsApp, and show me a preview first.",
        "output": {
            "plan": [
                {
                    "tool": "prepare_for_platform",
                    "args": {
                        "inputs": ["clip1.mp4", "clip2.mp4"],
                        "platform": "whatsapp",
                        "quality": "visually_good",
                        "preview": True,
                    },
                }
            ]
        },
    }
    cmds = lf.ffmpeg_rendering(example)["commands"]
    assert len(cmds) == 3, cmds
    assert cmds[0].startswith("ffmpeg ") and cmds[0].endswith(" clip1_preview.mp4")
    assert cmds[1].endswith(" clip1_whatsapp.mp4") and cmds[2].endswith(" clip2_whatsapp.mp4")
    assert not any(":\\" in c or ":/" in c or c.count("/") for c in cmds), cmds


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
