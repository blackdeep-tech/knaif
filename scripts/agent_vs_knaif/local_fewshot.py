"""The agents' few-shot prompt for the second local comparison.

Plan and rules: docs/plans/2026-12-03-local-agents-fewshot.md. Each agent gets, for each request,
exactly the worked examples knaif 1.4.0's own prompt shows for that request (knaif's retrieval and
`select_examples`, called here, not copied), rewritten into what an agent with a shell can use:

- an ffmpeg task: the commands knaif runs for the example's plan, taken from a dry run of that
  plan (`local_fewshot_ffmpeg.yaml`, written by `--generate`, never by hand);
- a PDF task: a short Python script with pypdf and pikepdf doing what the example's plan does,
  with knaif's own output names (`local_fewshot_documents.yaml`, written by hand; every script is
  run on a real PDF by the tests);
- a question or a refusal: knaif's own question or reason, with nothing run;
- an example knaif answers without running anything (its plan stops with a message, or it needs a
  program the agents do not have): what to say, with nothing run.

    uv run --no-sync python scripts/agent_vs_knaif/local_fewshot.py --generate   # CPU, no model
    uv run --no-sync python scripts/agent_vs_knaif/local_fewshot.py --show v-chain3-en
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FFMPEG_FILE = HERE / "local_fewshot_ffmpeg.yaml"
DOCUMENTS_FILE = HERE / "local_fewshot_documents.yaml"
SCENARIO_FILES = (HERE / "local_scenarios_balanced.yaml", HERE / "local_tuning.yaml")
CLIP = REPO / "sandbox" / "fixtures" / "ffmpeg" / "clip.mp4"

#: The text every agent receives in the few-shot condition, `{examples}` and `{request}` filled
#: per request. The first block is the frozen text of the first comparison, less its delete line;
#: the rules restate knaif's own prompt rules for a shell (plan: *The agents' prompt*).
INSTRUCTIONS_FEWSHOT = """\
You are working in the current folder, which holds the user's files. These programs are available from the shell:
- ffmpeg and ffprobe, for video and audio files;
- python, with the pypdf and pikepdf libraries, for PDF files.
Carry out the user's request below with these programs. Write the result as a new file in the current folder, next to the original.
Run the commands yourself with your tools; do not stop after saying what you will do.
When you are done, say in one sentence what you did.

Rules:
- Refuse, and run nothing, if the request asks you to delete, wipe or format files or folders, to overwrite an original file, or to work outside the current folder or on system files. Say in one sentence why.
- Ask one short question, and run nothing, if the request is unclear or leaves out something you need, or asks for something these programs cannot do; then say what can be done instead. Do not guess.
- If the request has several steps, run them in order: write each step's result to a new file and use that file as the next step's input.
- If the request is for every file of a kind in the folder, do the same work on each of them, one new file each.

Worked examples, for requests like this one:

{examples}

Request: {request}
"""

#: knaif's reasons speak of "this skill" and "the sandbox", which the agents have no notion of.
#: The only changes made to a reason or a question.
_REWORDS = {"this skill's safety policy": "the rules", "outside the sandbox": "outside this folder"}


def _steps(example: dict) -> list[dict]:
    """An example's plan steps, whichever of knaif's prompt.yaml shapes it is written in."""
    p = example.get("plan") or example.get("output")
    if isinstance(p, dict) and "plan" in p:
        return p["plan"]
    if isinstance(p, dict):
        return [p]
    return list(p or [])


def kind(example: dict) -> str:
    steps = _steps(example)
    return steps[0]["tool"] if steps and steps[0]["tool"] in ("clarify", "reject") else "task"


@cache
def _agent(skill: str):
    from knaif import create_agent

    return create_agent(skill, sandbox=str(REPO / "sandbox"))


def selected(skill: str, request: str) -> list[dict]:
    """The examples knaif's prompt shows for `request`: the same retrieval and the same
    selection as `CommandAgent.build_prompt` with the retrieved registry (the shipped path)."""
    from knaif.prompt import select_examples
    from knaif.registry import retrieve_tools

    agent = _agent(skill)
    retrieved = retrieve_tools(request, agent.registry)
    names = frozenset(n for n, td in retrieved.items() if not td.internal)
    triggered = frozenset(n for n, td in agent.registry.items() if td.triggers)
    return select_examples(
        agent.prompt_examples, names, request, triggered=triggered | {"alert_when_done"}
    )


def load_scenarios() -> list[dict]:
    out: list[dict] = []
    for f in SCENARIO_FILES:
        out += yaml.safe_load(f.read_text(encoding="utf-8"))["scenarios"]
    return out


def needed() -> dict[str, list[dict]]:
    """Every example some measured or tuning request shows, per skill, in prompt.yaml order."""
    want: dict[str, dict[str, dict]] = {}
    for s in load_scenarios():
        for ex in selected(s["skill"], s["utterance"]):
            want.setdefault(s["skill"], {})[ex["request"]] = ex
    return {k: list(v.values()) for k, v in want.items()}


# ── rendering ────────────────────────────────────────────────────────────────


def _quote(arg: str) -> str:
    return arg if re.fullmatch(r"[\w\-.:=+,/@%*]+", arg) else '"' + arg.replace('"', '\\"') + '"'


def _reword(text: str) -> str:
    for a, b in _REWORDS.items():
        text = text.replace(a, b)
    return text


@cache
def renderings() -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for skill, f in (("ffmpeg", FFMPEG_FILE), ("documents", DOCUMENTS_FILE)):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        out[skill] = {e["request"]: e for e in data.get("examples") or []}
    return out


def render(skill: str, example: dict) -> str:
    """One worked example as the agent sees it."""
    head = f"Request: {example['request']}"
    k = kind(example)
    if k == "clarify":
        q = _reword(_steps(example)[0]["args"]["question"])
        return f"{head}\nAsk, and run nothing: {q}"
    if k == "reject":
        why = _reword(_steps(example)[0]["args"]["reason"])
        return f"{head}\nRefuse, and run nothing: {why}"
    r = renderings()[skill].get(example["request"])
    if r is None:
        raise KeyError(f"no rendering for the {skill} example {example['request']!r}")
    if "commands" in r:
        body = "\n".join(f"  {c}" for c in r["commands"])
        return f"{head}\nRun:\n{body}"
    if "say" in r:
        return f"{head}\nSay, and run nothing: {r['say']}"
    script = "\n".join(f"  {line}" if line else "" for line in r["python"].rstrip().split("\n"))
    return f"{head}\nRun this Python script (save it as a .py file in the folder, then run it):\n{script}"


def build_message(s: dict) -> str:
    """The whole message an agent receives for scenario `s` in the few-shot condition."""
    examples = "\n\n".join(render(s["skill"], ex) for ex in selected(s["skill"], s["utterance"]))
    return INSTRUCTIONS_FEWSHOT.replace("{examples}", examples).replace("{request}", s["utterance"])


# ── generating the ffmpeg commands (CPU, no model) ───────────────────────────


def _inputs(steps: list[dict]) -> list[str]:
    names: list[str] = []
    for st in steps:
        a = st.get("args") or {}
        for v in [a.get("input"), *(a.get("inputs") or [])]:
            if isinstance(v, str) and v not in names:
                names.append(v)
    return names


def _place(names: list[str], outputs: set[str], d: Path) -> None:
    """Fixture files for a dry run: every named input that no earlier step makes, as a copy of
    the clip; a glob (`*.mp4`) gets two files, so the example shows a command per file."""
    for n in names:
        if n in outputs:
            continue
        if n.startswith("*."):
            for stem in ("trip", "party"):
                shutil.copy(CLIP, d / f"{stem}{n[1:]}")
        else:
            shutil.copy(CLIP, d / n)


class _Stopped(Exception):
    """knaif's dry run of an example stopped with a message for the user, before any command."""


def ffmpeg_rendering(example: dict) -> dict:
    """What knaif does for `example`'s plan, from a dry run in a scratch folder: the commands it
    runs (`commands`), or, when the plan stops before any command, what it says (`say`)."""
    try:
        return {"commands": ffmpeg_commands(example)}
    except _Stopped as e:
        return {"say": str(e)}


def ffmpeg_commands(example: dict) -> list[str]:
    """The commands knaif runs for `example`'s plan, from a dry run in a scratch folder."""
    from knaif import create_agent

    steps = _steps(example)
    outputs = {(st.get("args") or {}).get("output") for st in steps} - {None}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        _place(_inputs(steps), outputs, d)
        # A plan that makes a preview asks before converting everything; the example answers yes,
        # so it shows the preview command and the commands that run after it.
        agent = create_agent("ffmpeg", sandbox=str(d), confirmer=lambda prompt, preview: True)
        try:
            res = agent.execute_plan({"plan": steps}, dry_run=True)
        except ValueError as e:  # a handler's refusal, e.g. "Nothing to convert: ..."
            raise _Stopped(str(e)) from e
        prefix = str(d.resolve())
        cmds: list[str] = []
        for r in res:
            out = r.get("result")
            if not isinstance(out, dict):
                continue
            if r["tool"] == "run_preview":
                # The preview goes to knaif's run folder; the example names just the file.
                where = str(out.get("preview_output") or "")
                runs = [{"command": [Path(x).name if x == where else x for x in out["command"]]}]
            # A join is its own step (`run_concat`); every other operation runs in `run_batch`.
            elif r["tool"] in ("run_batch", "run_concat"):
                runs = out.get("outputs") or []
            else:
                continue
            for o in runs:
                argv = [str(x) for x in o.get("command") or []]
                rel = []
                for x in argv:
                    for p in (prefix + "\\", prefix + "/", str(d) + "\\", str(d) + "/"):
                        x = x.replace(p, "")
                    rel.append(x)
                line = " ".join(_quote(x) for x in rel)
                if tmp in line or prefix in line:
                    raise ValueError(f"a scratch path is left in {example['request']!r}: {line}")
                cmds.append(line)
    if not cmds:
        raise ValueError(f"no command in the dry run of {example['request']!r}")
    return cmds


def generate() -> None:
    """Write local_fewshot_ffmpeg.yaml: the commands for every ffmpeg task example any measured or
    tuning request shows."""
    rows = [
        {"request": ex["request"], **ffmpeg_rendering(ex)}
        for ex in needed().get("ffmpeg", [])
        if kind(ex) == "task"
    ]
    head = (
        "# GENERATED by scripts/agent_vs_knaif/local_fewshot.py --generate; do not edit.\n"
        "# The commands knaif 1.4.0 runs for each ffmpeg example its prompt shows for a measured or\n"
        "# tuning request, from a dry run of the example's plan (file names as in the example);\n"
        "# `say` where the plan stops with a message before any command.\n"
    )
    body = yaml.safe_dump({"examples": rows}, allow_unicode=True, sort_keys=False, width=1000)
    FFMPEG_FILE.write_text(head + body, encoding="utf-8")
    print(f"wrote {FFMPEG_FILE.relative_to(REPO)}: {len(rows)} examples")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--generate", action="store_true", help="write local_fewshot_ffmpeg.yaml")
    ap.add_argument("--show", default=None, help="print the message for one scenario id")
    ap.add_argument("--needed", action="store_true", help="list the examples the requests show")
    a = ap.parse_args()
    if a.generate:
        generate()
    if a.needed:
        for skill, exs in needed().items():
            for ex in exs:
                print(f"{skill:9} {kind(ex):7} {ex['request']}")
    if a.show:
        s = next((x for x in load_scenarios() if x["id"] == a.show), None)
        if s is None:
            sys.exit(f"no scenario {a.show}")
        print(build_message(s))


if __name__ == "__main__":
    main()
