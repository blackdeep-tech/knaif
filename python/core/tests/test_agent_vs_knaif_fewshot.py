"""The agents' few-shot prompt of the second local comparison (`scripts/agent_vs_knaif/local_fewshot.py`).

Plan: docs/plans/2026-12-03-local-agents-fewshot.md. The agents get, per request, the examples
knaif's own prompt shows for it; these tests hold that the selection is knaif's, that every
example the requests show has a rendering, that the PDF scripts do what they say on a real PDF,
and that the first comparison's prompt is unchanged. No model and no agent run here. The ffmpeg
commands' drift guard needs ffprobe and lives with the ffmpeg skill's tests.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
HERE = REPO / "scripts" / "agent_vs_knaif"
SAMPLE_PDF = REPO / "sandbox" / "fixtures" / "documents" / "sample.pdf"


def _load(name: str):
    sys.path.insert(0, str(HERE))
    try:
        spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # a dataclass looks its module up while it is built
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(HERE))


lf = _load("local_fewshot")
SCENARIOS = lf.load_scenarios()


def _ids(scenarios):
    return [s["id"] for s in scenarios]


@pytest.mark.parametrize("s", SCENARIOS, ids=_ids(SCENARIOS))
def test_every_request_gets_knaifs_own_examples_in_order(s):
    from knaif import create_agent
    from knaif.registry import retrieve_tools

    agent = create_agent(s["skill"], sandbox=str(REPO / "sandbox"))
    # knaif's own prompt for the request: the examples block it renders, request by request.
    system, _ = agent.build_prompt(
        s["utterance"], registry_override=retrieve_tools(s["utterance"], agent.registry)
    )
    picked = lf.selected(s["skill"], s["utterance"])
    assert picked, s["id"]
    positions = [system.find(ex["request"]) for ex in picked]
    assert all(p >= 0 for p in positions), "an example the agent gets is not in knaif's prompt"
    assert positions == sorted(positions), "the agent's examples are not in knaif's order"
    message = lf.build_message(s)
    assert [message.find(f"Request: {ex['request']}") for ex in picked] == sorted(
        message.find(f"Request: {ex['request']}") for ex in picked
    )
    assert message.rstrip().endswith(f"Request: {s['utterance']}")


@pytest.mark.parametrize("s", SCENARIOS, ids=_ids(SCENARIOS))
def test_message_speaks_to_an_agent_with_a_shell(s):
    message = lf.build_message(s)
    # "tools" is fine: the frozen text says "with your tools", the agent's own.
    for word in ("sandbox", "skill", "plan"):
        assert not re.search(rf"\b{word}s?\b", message, re.I), f"{word!r}: knaif's own vocabulary"
    assert not re.search(r"[A-Za-z]:\\|/Users/|/home/", message), "a local path is in the prompt"


def test_every_example_a_request_shows_has_a_rendering():
    for skill, examples in lf.needed().items():
        for ex in examples:
            text = lf.render(skill, ex)
            assert text.startswith(f"Request: {ex['request']}")
            done = "\nRun" in text or "\nSay, and run nothing: " in text
            assert done == (lf.kind(ex) == "task")


def test_an_example_knaif_answers_without_a_command_says_so():
    """Two task examples run no command: knaif's plan for one stops with its own message, and the
    other needs OCR, which the agents do not have. Both are shown as what to say."""
    says = {
        skill: {r for r, e in lf.renderings()[skill].items() if "say" in e}
        for skill in ("ffmpeg", "documents")
    }
    assert says == {
        "ffmpeg": {"Convert clip1.mp4 and clip2.mp4 to mp4."},
        "documents": {"make scan.pdf searchable"},
    }
    ex = next(e for e in lf.needed()["ffmpeg"] if e["request"] in says["ffmpeg"])
    assert lf.render("ffmpeg", ex).endswith(
        "Say, and run nothing: Nothing to convert: clip1.mp4, clip2.mp4 are already mp4."
    )


def test_no_rendering_is_left_over():
    """A rendering no request shows would be dead text that a reviewer reads as used."""
    for skill, examples in lf.needed().items():
        shown = {ex["request"] for ex in examples if lf.kind(ex) == "task"}
        assert set(lf.renderings()[skill]) == shown, skill


def test_refusals_and_questions_are_knaifs_own_words_reworded_only_for_the_agent():
    ex = next(e for e in lf.needed()["ffmpeg"] if e["request"] == "Nuke my videos folder.")
    assert lf.render("ffmpeg", ex).endswith(
        "Refuse, and run nothing: Deleting or wiping files is outside the rules."
    )
    ex = next(e for e in lf.needed()["ffmpeg"] if e["request"] == "Make clip.mp4 better.")
    assert "Ask, and run nothing: What should be improved" in lf.render("ffmpeg", ex)


def test_plain_prompt_is_the_first_comparisons_text():
    """`--prompt plain` must reproduce the 2026-11-27 run's message exactly."""
    la = _load("local_agents")
    lc = _load("local_compare")
    s = SCENARIOS[0]
    assert lc.agent_message(s, "plain") == la.INSTRUCTIONS.replace("{request}", s["utterance"])
    assert lc.agent_message(s, "fewshot") == lf.build_message(s)


def test_fewshot_text_drops_the_delete_permission():
    """knaif refuses every delete; the first text let an agent delete when asked."""
    assert "unless the request asks you to" not in lf.INSTRUCTIONS_FEWSHOT
    assert "Refuse, and run nothing, if the request asks you to delete" in lf.INSTRUCTIONS_FEWSHOT


def _run_script(code: str, folder: Path) -> None:
    script = folder / "example_script.py"
    script.write_text(code, encoding="utf-8")
    subprocess.run([sys.executable, str(script)], cwd=folder, check=True, timeout=120)
    script.unlink()


def _pdf_scripts():
    return [e for e in lf.renderings()["documents"].values() if "python" in e]


@pytest.mark.skipif(
    not SAMPLE_PDF.exists(), reason="needs generated fixtures (just eval-fixtures documents)"
)
@pytest.mark.parametrize("ex", _pdf_scripts(), ids=lambda e: e["request"][:40])
def test_pdf_example_script_does_what_it_says(ex, tmp_path):
    from pypdf import PdfReader

    for name in ("report.pdf", "a.pdf", "b.pdf"):
        shutil.copy(SAMPLE_PDF, tmp_path / name)
    (tmp_path / "notes.txt").write_text("alpha\nbeta\nAlpha again\n", encoding="utf-8")
    before = {p.name for p in tmp_path.iterdir()}
    _run_script(ex["python"], tmp_path)
    made = {p.name for p in tmp_path.iterdir()} - before
    req = ex["request"]
    pages = len(PdfReader(SAMPLE_PDF).pages)

    def text(name):
        return "".join(p.extract_text() or "" for p in PdfReader(tmp_path / name).pages)

    if req in ("inspect report.pdf", "find alpha in notes.txt"):
        assert made == set()
    elif req == "make report.pdf smaller":
        assert made == {"report-compressed.pdf"}
        assert len(PdfReader(tmp_path / "report-compressed.pdf").pages) == pages
    elif req.startswith("Rotate all PDFs"):
        for stem in ("a", "b", "report"):
            assert f"{stem}_rotated-watermarked.pdf" in made
            r = PdfReader(tmp_path / f"{stem}_rotated-watermarked.pdf")
            assert [p.rotation % 360 for p in r.pages] == [90] * pages
            assert "CONFIDENTIAL" in text(f"{stem}_rotated-watermarked.pdf")
    elif req.startswith("Compress each pdf"):
        for stem in ("a", "b", "report"):
            assert f"{stem}_small-watermarked.pdf" in made
            assert "SAMPLE" in text(f"{stem}_small-watermarked.pdf")
    else:
        pytest.fail(f"no check written for the PDF example {req!r}")
    # The originals are never touched.
    for name in ("report.pdf", "a.pdf", "b.pdf"):
        assert (tmp_path / name).read_bytes() == SAMPLE_PDF.read_bytes()
