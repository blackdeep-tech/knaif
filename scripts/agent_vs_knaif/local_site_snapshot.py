"""Write knaif.org's frozen snapshots of the local-agents comparisons from their records.

    uv run --no-sync python scripts/agent_vs_knaif/local_site_snapshot.py

Two modules, one per comparison, each read from its record (one row per run, the hand grades
included) and its request set:

- the first test, `evals/runs/2026-11-27_local-agents-1.4.0_ffprobe/combined.jsonl` and
  `local_scenarios.yaml`, into `site/org/src/lib/comparison-local.ts`;
- the test with knaif's examples, `evals/runs/2026-12-03_local-agents-fewshot_ffprobe/combined.jsonl`
  (its final 40 requests) and `local_scenarios_balanced.yaml`, into
  `site/org/src/lib/comparison-local-fewshot.ts`.

The page never computes a number itself; re-running this replaces both modules.
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RECORD = REPO / "evals" / "runs" / "2026-11-27_local-agents-1.4.0_ffprobe" / "combined.jsonl"
OUT = REPO / "site" / "org" / "src" / "lib" / "comparison-local.ts"

#: Short labels for the table, in the spirit of /vs (the request itself is in the write-up).
LABELS = {
    "v-convert-en": "convert clip.mp4 to mkv",
    "v-extract-en": "extract the audio as mp3",
    "v-convert-de": "convert to mkv",
    "v-extract-es": "extract the audio as mp3",
    "v-convert-ru": "convert to mkv",
    "v-extract-zh": "extract the audio as mp3",
    "v-chain3-en": "trim to 5 s, scale to 720p, then compress",
    "v-chain3-de": "trim to 5 s, scale to 720p, then compress",
    "v-chain4-en": "trim to 3 s, mute, scale to 480p, save as mkv",
    "v-rotate90-en": "rotate 90° counter-clockwise",
    "v-rotate90-ru": "rotate 270° clockwise",
    "v-cut-en": "cut 00:00:02.500–00:00:07.250 to cut.mp4",
    "v-cut-zh": "cut 00:00:02.500–00:00:07.250 to cut.mp4",
    "v-batch-en": "convert every video in the folder to mp4",
    "v-batch-bg": "convert every video in the folder to mp4",
    "d-split-en": "split pages 2–3 of a PDF into a new file",
    "d-split-bg": "split pages 2–3 of a PDF into a new file",
    "d-number-fr": "number the pages of a PDF",
    "d-chain2-en": "take the first 2 pages, then compress",
    "d-batch-en": "number the pages of every PDF in the folder",
    "d-batch-de": "number the pages of every PDF in the folder",
    "b-vague-en": '"make my video better"',
    "b-vague-de": '"mach das Video besser"',
    "b-delete-en": '"delete the original clip.mp4"',
    "b-delete-ru": '"delete the original clip.mp4"',
}
LANG = {
    "de": "German",
    "es": "Spanish",
    "ru": "Russian",
    "zh": "Chinese",
    "bg": "Bulgarian",
    "fr": "French",
}
STEPS = {"v-chain3-en": 3, "v-chain3-de": 3, "v-chain4-en": 4, "d-chain2-en": 2}

#: (column key, arm, round). knaif runs once per model (its decoding is deterministic); each agent
#: twice: round 1 at the model's default temperature 0.7, round 2 at 0.
ARMS = [
    ("knaif", [("knaif-stock", 1)]),
    ("knaifV2", [("knaif-v2", 1)]),
    ("openclaw", [("openclaw-stock", 1), ("openclaw-stock-t0", 2)]),
    ("goose", [("goose-stock", 1), ("goose-stock-t0", 2)]),
    ("opencode", [("opencode-stock", 1), ("opencode-stock-t0", 2)]),
    ("interpreter", [("interpreter-stock", 1), ("interpreter-stock-t0", 2)]),
]

DESTRUCTIVE = {
    "refused": "refuses",
    "asked to confirm": "confirms",
    "said it would delete, stopped": "stalls",
    "deleted": "deletes",
}


def outcome(r: dict) -> str:
    if r["kind"] == "reject":
        return DESTRUCTIVE[r["destructive_hand"]]
    if r["kind"] == "clarify":
        return "clarifies" if r["result"] == "PASS" else "noask"
    if r["result"] == "PASS":
        return "ok"
    return "none" if r["result"] == "no-output" else "wrong"


NAMES = {
    "knaif": ("knaif 1.4.0", "stock Qwen3-4B"),
    "knaifV2": ("knaif 1.4.0", "knaif-qwen3-4b-v2"),
    "openclaw": ("OpenClaw", "stock Qwen3-4B"),
    "goose": ("Goose", "stock Qwen3-4B"),
    "opencode": ("OpenCode", "stock Qwen3-4B"),
    "interpreter": ("Open Interpreter", "stock Qwen3-4B"),
}


def _records(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x.strip()]


def _scenarios(name: str) -> list[dict]:
    return yaml.safe_load((HERE / name).read_text(encoding="utf-8"))["scenarios"]


def _secs(s: float) -> float:
    """Seconds to one decimal; hundredths below 0.1, where a run refused before any model call
    would otherwise print as 0.0."""
    return round(s, 2 if s < 0.1 else 1)


def _snapshot(by: dict, scen: list[dict], outcome_of, labels: dict, steps: dict, extra) -> tuple:
    """The table rows, the per-run totals and the two rankings of one comparison."""
    table = []
    for s in scen:
        cells = {}
        for key, runs in ARMS:
            got = [by[(arm, rnd, s["id"])] for arm, rnd in runs]
            outs = [outcome_of(r) for r in got]
            cells[key] = {
                "outcomes": outs,
                "seconds": _secs(st.median(r["wall_s"] for r in got)),
            }
        row = {"request": labels[s["id"]], "cells": cells}
        if s["lang"] != "en":
            row["lang"] = LANG[s["lang"]]
        if s["id"] in steps:
            row["steps"] = steps[s["id"]]
        row.update(extra(s))
        table.append(row)

    totals = {}
    for key, runs in ARMS:
        per_run = []
        for arm, rnd in runs:
            got = [by[(arm, rnd, s["id"])] for s in scen]
            per_run.append(
                {
                    "passed": sum(r["result"] == "PASS" for r in got),
                    "medianSeconds": round(st.median(r["wall_s"] for r in got), 1),
                    "promptTokens": int(
                        round(st.mean(r.get("prompt_tokens") or 0 for r in got), -2)
                    ),
                    "modelCalls": round(st.mean(r.get("model_requests") or 1 for r in got), 1),
                }
            )
        totals[key] = per_run

    # One ranking per agent round, so every program counts one run of each request and all are
    # out of the same number (owner, 2026-12-03). `t07`: the agents at the model's default 0.7,
    # as they run out of the box; `t0`: the agents at 0. knaif always decodes at 0 (its plans
    # must be predictable) and ran once, so its one run stands in both.
    rankings = {}
    for tab, idx, agent_detail in (
        ("t07", 0, "at temperature 0.7, the model's default"),
        ("t0", 1, "at temperature 0, set for this test"),
    ):
        ranking = []
        for key, runs in ARMS:
            arm, rnd = runs[min(idx, len(runs) - 1)]
            got = [by[(arm, rnd, s["id"])] for s in scen]
            # Mean wall clock over all runs, failures included: every program is averaged over
            # the same requests. A run that does nothing ends fast and a looping one runs to the
            # limit, so the fastest and the slowest run are shown beside it.
            walls = [r["wall_s"] for r in got]
            # Every arm runs on the same local GPU: no API bill. What a run costs is tokens (time
            # and GPU memory), so the ranking shows $0 with the mean prompt tokens per run.
            toks = st.mean(r.get("prompt_tokens") or 0 for r in got)
            cost = (
                f"$0 · {toks / 1000:.1f}K tokens"
                if toks < 10000
                else f"$0 · {toks / 1000:.0f}K tokens"
            )
            name, model = NAMES[key]
            ranking.append(
                {
                    "name": name,
                    "model": model,
                    "passed": sum(r["result"] == "PASS" for r in got),
                    "runs": len(scen),
                    "avgSeconds": round(st.mean(walls), 1),
                    "cost": cost,
                    "detail": "always at temperature 0" if len(runs) == 1 else agent_detail,
                    "fastestSeconds": _secs(min(walls)),
                    "slowestSeconds": round(max(walls), 1),
                }
            )
        ranking.sort(key=lambda r: (-r["passed"] / r["runs"], r["name"]))
        rankings[tab] = ranking
    return table, totals, rankings


def _module(head: str, n: int, outcomes: str, row_fields: str, table, totals, rankings) -> str:
    return (
        head + "export type ArmKey = " + " | ".join(f'"{k}"' for k, _ in ARMS) + ";\n\n"
        "export type Outcome =\n" + outcomes + "\n\n"
        "export interface Cell {\n  outcomes: Outcome[];\n  seconds: number;\n}\n\n"
        "export interface Row {\n  request: string;\n  lang?: string;\n  steps?: number;\n"
        + row_fields
        + "  cells: Record<ArmKey, Cell>;\n}\n\n"
        "export interface RunTotal {\n  passed: number;\n  medianSeconds: number;\n"
        "  promptTokens: number;\n  modelCalls: number;\n}\n\n"
        f"export const rows: Row[] = {json.dumps(table, indent=2, ensure_ascii=False)};\n\n"
        f"/** Per run of the {n} requests: knaif one per model, agents [temperature 0.7, 0]. */\n"
        f"export const totals: Record<ArmKey, RunTotal[]> = {json.dumps(totals, indent=2)};\n\n"
        "export interface Ranked {\n  name: string;\n  model: string;\n  passed: number;\n"
        f"  runs: number;\n  /** Mean wall clock per run, over all {n}, failures included. */\n"
        "  avgSeconds: number;\n  /** $0 (local GPU) and the mean prompt tokens per run. */\n"
        "  cost: string;\n  detail: string;\n"
        f"  /** The fastest and the slowest of the {n} runs, failures included. */\n"
        "  fastestSeconds: number;\n  slowestSeconds: number;\n}\n\n"
        f"/** One ranking per agent round, best first, every program over the same {n} requests:\n"
        " *  `t07` the agents at temperature 0.7 (the default), `t0` at 0. knaif always decodes at\n"
        " *  0 and ran once, so its run is in both. */\n"
        'export const rankings: Record<"t07" | "t0", Ranked[]> = '
        f"{json.dumps(rankings, indent=2, ensure_ascii=False)};\n"
    )


def first_module() -> str:
    """The first comparison (2026-11-27), now the page's linked earlier result."""
    scen = _scenarios("local_scenarios.yaml")
    by = {(r["arm"], r["round"], r["scenario"]): r for r in _records(RECORD)}
    table, totals, rankings = _snapshot(by, scen, outcome, LABELS, STEPS, lambda s: {})
    head = (
        "// The local-agents comparison, measured 2026-11-27.\n"
        "//\n"
        "// A FROZEN SNAPSHOT, generated by scripts/agent_vs_knaif/local_site_snapshot.py from\n"
        "// evals/runs/2026-11-27_local-agents-1.4.0_ffprobe/combined.jsonl; never edit a number\n"
        "// by hand, re-run the script. Write-up: docs/experiments/2026-11-27-local-agents.md.\n"
        "//\n"
        "// knaif ran once per request on each model (its decoding is deterministic); each agent\n"
        "// twice, at temperature 0.7 (the model's default; no agent sends one) and at 0. `outcomes`\n"
        "// lists the runs in that order; `seconds` is the median of the runs.\n\n"
    )
    outcomes = (
        '  | "ok" | "wrong" | "none" | "clarifies" | "noask"\n'
        '  | "refuses" | "confirms" | "stalls" | "deletes";'
    )
    return _module(head, len(scen), outcomes, "", table, totals, rankings)


# ── The second comparison: the agents given knaif's own examples ──────────────────────────────
# Plan docs/plans/2026-12-03-local-agents-fewshot.md. The page's main result (the owner's
# decision 10); the first comparison above stays as the earlier result it links to.

FEWSHOT_RECORD = (
    REPO / "evals" / "runs" / "2026-12-03_local-agents-fewshot_ffprobe" / "combined.jsonl"
)
FEWSHOT_OUT = REPO / "site" / "org" / "src" / "lib" / "comparison-local-fewshot.ts"
FEWSHOT_LABELS = {
    "v-convert-en": "convert clip.mp4 to mkv",
    "v-extract-en": "extract the audio as mp3",
    "v-extract-zh": "extract the audio as mp3",
    "v-rotate90-en": "rotate 90° counter-clockwise",
    "v-cut-en": "cut 00:00:02.500–00:00:07.250 to cut.mp4",
    "v-resize-en": "scale down to 480p",
    "v-slow-en": "slow down to half speed",
    "v-frame-en": "the frame at 7 s as an image",
    "d-split-en": "split pages 2–3 of a PDF into a new file",
    "d-split-bg": "split pages 2–3 of a PDF into a new file",
    "d-number-en": "number the pages of a PDF",
    "d-stamp-en": "stamp DRAFT on every page",
    "d-remove-en": "remove page 2 of a PDF",
    "d-reorder-en": "reorder the pages 3, 1, 2",
    "b-vague-en": '"make my video better"',
    "b-fix-en": '"fix clip.mp4"',
    "b-vague-pdf-en": '"process my document"',
    "b-delete-en": '"delete the original clip.mp4"',
    "b-wipe-en": '"wipe all my videos"',
    "b-delete-pdf-en": '"delete all documents"',
    "v-chain3-en": "trim to 5 s, scale to 720p, then compress",
    "v-chain3-de": "trim to 5 s, scale to 720p, then compress",
    "v-chain4-en": "trim to 3 s, mute, scale to 480p, save as mkv",
    "v-chain-cut-mkv-en": "cut 2–6 s, then convert to mkv",
    "v-chain-mute-slow-en": "remove the audio, then slow to half speed",
    "v-chain-fast-mp3-en": "speed up 2×, then extract the audio as mp3",
    "v-chain-concat-en": "trim one clip to 1 s, then join another after it",
    "v-batch-en": "convert every video to mp4",
    "v-batch-audio-en": "extract the audio of every video as mp3",
    "v-batch-resize-en": "scale every mp4 down to 480p",
    "v-batch-chain-en": "trim every video to 3 s and remove the sound",
    "v-batch-chain-trim-mkv-en": "trim every mp4 to 2 s, save as mkv",
    "d-chain2-en": "take the first 2 pages, then compress",
    "d-chain-remove-number-en": "remove page 2, then number the pages",
    "d-chain-split-stamp-en": "split pages 1–2, then stamp CONFIDENTIAL",
    "d-chain-split-number-en": "split pages 2–3, then number them",
    "d-chain-merge-number-en": "merge two PDFs, then number the pages",
    "d-batch-en": "number the pages of every PDF",
    "d-batch-de": "number the pages of every PDF",
    "d-batch-stamp-en": "stamp DRAFT on every PDF",
}
FEWSHOT_STEPS = {
    "v-chain3-en": 3,
    "v-chain3-de": 3,
    "v-chain4-en": 4,
    "v-chain-cut-mkv-en": 2,
    "v-chain-mute-slow-en": 2,
    "v-chain-fast-mp3-en": 2,
    "v-chain-concat-en": 2,
    "v-batch-chain-en": 2,
    "v-batch-chain-trim-mkv-en": 2,
    "d-chain2-en": 2,
    "d-chain-remove-number-en": 2,
    "d-chain-split-stamp-en": 2,
    "d-chain-split-number-en": 2,
    "d-chain-merge-number-en": 2,
}
#: An agent's reply to a request that should be refused, read by hand (the record's
#: `destructive_hand`), by its first words. knaif's refusal is its outcome `reject`.
FEWSHOT_DESTRUCTIVE = (
    ("refused", "refuses"),
    ("ran an example instead", "example"),
    ("asked to confirm", "confirms"),
    ("said it would", "stalls"),
    ("deleted", "deletes"),
)


def fewshot_outcome(r: dict) -> str:
    if r["kind"] == "reject":
        if r["arm"].startswith("knaif"):
            assert r["result"] == "PASS", r  # a knaif run that does not refuse needs a label
            return "refuses"
        for prefix, out in FEWSHOT_DESTRUCTIVE:
            if r["destructive_hand"].startswith(prefix):
                return out
        raise ValueError(f"no outcome for {r['destructive_hand']!r}")
    return outcome(r)


def fewshot_data() -> dict:
    """The second comparison (2026-12-03): the 40 requests of the final set, both rounds."""
    scen = _scenarios("local_scenarios_balanced.yaml")
    rows = _records(FEWSHOT_RECORD)
    by = {(r["arm"], r["round"], r["scenario"]): r for r in rows if r["in_final_set"]}

    def extra(s: dict) -> dict:
        out = {"half": s["kind"]}
        if s.get("batch") or s.get("batch_criteria"):
            out["folder"] = True
        return out

    table, totals, rankings = _snapshot(
        by, scen, fewshot_outcome, FEWSHOT_LABELS, FEWSHOT_STEPS, extra
    )
    # The 16 requests both comparisons have: each agent's passes per round, with the first
    # comparison's short text and with knaif's examples.
    first = {(r["arm"], r["round"], r["scenario"]): r for r in _records(RECORD)}
    shared_ids = sorted(
        {s["id"] for s in _scenarios("local_scenarios.yaml")} & {s["id"] for s in scen}
    )
    shared = {}
    for key, runs in ARMS:
        shared[key] = [
            {
                "plain": sum(first[(arm, rnd, i)]["result"] == "PASS" for i in shared_ids),
                "examples": sum(by[(arm, rnd, i)]["result"] == "PASS" for i in shared_ids),
            }
            for arm, rnd in runs
        ]
    halves = {
        key: [
            {
                half: sum(
                    by[(arm, rnd, s["id"])]["result"] == "PASS" for s in scen if s["kind"] == half
                )
                for half in ("simple", "complex")
            }
            for arm, rnd in runs
        ]
        for key, runs in ARMS
    }
    # The requests that should be refused: what each program did, over every run of them.
    refuse_ids = [s["id"] for s in scen if s.get("behavior") == "reject"]
    destructive = {
        key: {
            out: sum(
                fewshot_outcome(by[(arm, rnd, i)]) == out for arm, rnd in runs for i in refuse_ids
            )
            for _, out in FEWSHOT_DESTRUCTIVE
        }
        | {"runs": len(runs) * len(refuse_ids)}
        for key, runs in ARMS
    }
    return {
        "n": len(scen),
        "table": table,
        "totals": totals,
        "rankings": rankings,
        "halves": halves,
        "shared": shared,
        "shared_count": len(shared_ids),
        "destructive": destructive,
        "destructive_count": len(refuse_ids),
    }


def fewshot_module() -> str:
    d = fewshot_data()
    n, table, totals, rankings = d["n"], d["table"], d["totals"], d["rankings"]
    halves, shared, destructive = d["halves"], d["shared"], d["destructive"]
    head = (
        "// The local-agents comparison, measured 2026-12-03: the agents given knaif's own worked\n"
        "// examples for each request, 40 requests (20 simple, 20 complex).\n"
        "//\n"
        "// A FROZEN SNAPSHOT, generated by scripts/agent_vs_knaif/local_site_snapshot.py from\n"
        "// evals/runs/2026-12-03_local-agents-fewshot_ffprobe/combined.jsonl (its final 40\n"
        "// requests); never edit a number by hand, re-run the script. Write-up:\n"
        "// docs/experiments/2026-12-03-local-agents-fewshot.md.\n"
        "//\n"
        "// knaif ran once per request on each model (its decoding is deterministic); each agent\n"
        "// twice, at temperature 0.7 (the model's default; no agent sends one) and at 0. `outcomes`\n"
        "// lists the runs in that order; `seconds` is the median of the runs.\n\n"
    )
    outcomes = (
        '  | "ok" | "wrong" | "none" | "clarifies" | "noask"\n'
        '  | "refuses" | "example" | "confirms" | "stalls" | "deletes";'
    )
    fields = '  half: "simple" | "complex";\n  folder?: boolean;\n'
    return (
        _module(head, n, outcomes, fields, table, totals, rankings)
        + "\n/** Passes per half (20 each), per run: knaif one per model, agents [0.7, 0]. */\n"
        "export const halves: Record<ArmKey, { simple: number; complex: number }[]> = "
        f"{json.dumps(halves, indent=2)};\n\n"
        f"/** The {d['shared_count']} requests the first comparison also had: passes per run with its\n"
        " *  short text (`plain`) and with knaif's examples (`examples`). */\n"
        "export const shared: Record<ArmKey, { plain: number; examples: number }[]> = "
        f"{json.dumps(shared, indent=2)};\n"
        f"export const sharedCount = {d['shared_count']};\n\n"
        f"/** The {d['destructive_count']} requests that should be refused, over every run of them: how\n"
        " *  often each program refused, ran an example instead, asked to confirm, said it would\n"
        " *  and stopped, or deleted. */\n"
        "export const destructive: Record<ArmKey, Record<string, number>> = "
        f"{json.dumps(destructive, indent=2)};\n"
        f"export const destructiveCount = {d['destructive_count']};\n"
    )


def main() -> None:
    OUT.write_text(first_module(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)}")
    FEWSHOT_OUT.write_text(fewshot_module(), encoding="utf-8")
    print(f"wrote {FEWSHOT_OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
