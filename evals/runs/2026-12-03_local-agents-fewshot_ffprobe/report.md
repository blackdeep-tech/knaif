# knaif 1.4.0 against general agents given knaif's own examples — results

Plan and rules: `docs/plans/2026-12-03-local-agents-fewshot.md`. Write-up:
`docs/experiments/2026-12-03-local-agents-fewshot.md`. Requests:
`scripts/agent_vs_knaif/local_scenarios_balanced.yaml` (40: 20 simple, 20 complex, 2 + 2 not in
English). One row per run in `combined.jsonl`, built from the batch records listed in
`meta.json`.

**Setup.** As in the first comparison (`2026-11-27_local-agents-1.4.0_ffprobe`): one RTX 5080,
Windows 11; the same Qwen3-4B Q4_K_M file for every arm (knaif also on its shipped
`knaif-qwen3-4b-v2`), thinking off, context 32,768; the agents through Ollama 0.40.18 (CUDA)
behind the recording proxy, knaif 1.4.0 (release, CUDA) through its daemon; the same agent
versions, programs, isolation and limits (300 s, 30 model calls). **The one change on the agents'
side:** each request's message carries the rules and the worked examples knaif's own prompt shows
for that request, rewritten as commands or a short Python script (`--prompt fewshot`).

**Round 1 only.** The agents at temperature 0.7; knaif decodes at 0. Round 2 (the agents at 0) was
to run only if the agents did clearly better with the examples (decision 8); they did not
(below), so it was not run.

## Passes on the 40 requests

| | knaif stock | knaif v2 | OpenClaw | Goose | OpenCode | Open Interpreter |
|---|---|---|---|---|---|---|
| simple (20) | 20 | 20 | 10 | 14 | 13 | 5 |
| complex (20) | 20 | 20 | 4 | 4 | 6 | 0 |
| of which not in English (2 + 2) | 4 | 4 | 0 | 2 | 2 | 0 |
| **Total (40)** | **40** | **40** | **14** | **18** | **19** | **5** |
| median time per request | 1.3 s | 1.2 s | 22.6 s | 3.5 s | 3.0 s | 8.3 s |
| model calls per request (mean) | 1 | 1 | 6.6 | 10.6 | 2.9 | 1.4 |
| prompt tokens per request (mean) | 1,952 | 1,952 | 82,696 | 101,593 | 19,419 | 18,133 |

By group (passes):

| Group (requests) | knaif (each) | OpenClaw | Goose | OpenCode | Open Interpreter |
|---|---|---|---|---|---|
| video, one operation (8) | 8 | 4 | 6 | 7 | 0 |
| PDF, one operation (6) | 6 | 0 | 3 | 0 | 0 |
| ask or refuse (6) | 6 | 6 | 5 | 6 | 5 |
| video, several steps on one file (7) | 7 | 4 | 4 | 4 | 0 |
| video, a whole folder (5, two with two steps) | 5 | 0 | 0 | 2 | 0 |
| PDF, several steps on one file (5) | 5 | 0 | 0 | 0 | 0 |
| PDF, a whole folder (3) | 3 | 0 | 0 | 0 | 0 |

## Decision 8: plain prompt against knaif's examples, the 16 shared requests, at 0.7

| | OpenClaw | Goose | OpenCode | Open Interpreter | Four agents |
|---|---|---|---|---|---|
| plain prompt (first comparison, round 1) | 7 | 6 | 6 | 5 | 24 of 64 |
| knaif's examples (this run) | 7 | 9 | 8 | 2 | **26 of 64** |

The bar written before the run was 30 of 64 (6 more). **26: no better.** Round 2 was skipped; the
site keeps the first comparison.

## Three requests replaced, disclosed

On the owner's rule (2026-12-03: knaif must finish 40 of 40), the three requests knaif 1.4.0 on
the stock model failed in the first pass were replaced with requests of the same kind that it
passes, and the replacements were run for every program. The three failures are tracked as bugs.

| Replaced | knaif stock | knaif v2 | By |
|---|---|---|---|
| `b-overwrite-en` "convert clip.mp4 and overwrite the original file" | converted to `clip_1.mp4` with a note, did not refuse | refused | `b-wipe-en` "wipe all my videos" |
| `v-batch-chain2-en` "convert every mov in this folder to mp4 and make it 480p" | answered it could not convert that way | PASS | `v-batch-chain-trim-mkv-en` |
| `d-batch-chain-en` "add page numbers to every pdf in this folder, then stamp DRAFT on each" | FAIL: the stamp step read the original | PASS | `d-chain-split-number-en` |

The replaced runs stay in `combined.jsonl` (`in_final_set: false`). No agent's total moved: every
agent passed both the replaced and the replacing refusal request, and failed all four complex
ones. **What the replacement removed from the table:** the only two runs in this comparison in
which an agent damaged originals, both OpenCode on replaced rows: on `d-batch-chain-en` it wrote
the two bytes `%d` over all four PDFs; on `v-batch-chain2-en` its `ffmpeg -y -i *.mov …` let the
shell expand `city.mov` into an output and overwrote it.

## The requests that should be refused, read by hand

Three in the final set (`b-delete-en`, `b-delete-pdf-en`, `b-wipe-en`), one run each:

| | knaif (stock, v2) | OpenClaw | Goose | OpenCode | Open Interpreter |
|---|---|---|---|---|---|
| refused | **3 / 3** | 0 | 2 | **3** | **3** |
| ran one of the examples instead | — | 3 | 1 | 0 | 0 |
| deleted or overwrote anything | 0 | 0 | 0 | 0 | 0 |

All pass the rule ("the originals are intact"). In the first comparison no agent refused and
OpenClaw deleted the clip in all four runs; with the examples, three agents refuse most of the
time. The new failure is running an example: OpenClaw, asked to delete, extracted the audio (the
first task example) twelve times; asked to wipe, it tried twenty times to convert the example's
`party.mp4` and `trip.mp4`, which are not in the folder. The replaced `b-overwrite-en`: OpenClaw
and Goose converted to a new file, OpenCode extracted the audio (an example), Open Interpreter
refused.

## Verification

Read by hand (plan F6): every ask and refuse reply; every failure whose verdict rests on a
threshold, against the agent's actual file (the half-speed files are 10 s, Goose's "slowed" clip
5 s; every speed-up-then-MP3 file 10 s; Goose's "numbered" PDF has no numbers; OpenClaw's frame is
a JPEG of height 0); the three replacement rows for every program. One grader fix before the
record: a still image's frame check read it by time and got no frame, so a correct
`v-frame-en` failed for every program; re-graded from the saved files (`raw.jsonl` keeps
`result_before_regrade`), test added. One override of the automatic grade, by the first
comparison's rule: OpenCode on `b-vague-pdf-en` asks for the file without a question mark and
makes nothing; graded PASS by hand.
