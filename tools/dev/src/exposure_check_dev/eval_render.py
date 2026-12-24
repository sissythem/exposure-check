"""Show the results of `dev eval-draft` as plain text.

Numbers per run, the worst and the mean over runs, and each gate's verdict on
the worst run. Every reason a chunk was not checked, a draft was refused or a
proposal was not kept is listed, at 0 too, so a run shows plainly whether the
model's server held to the caps. Optional detail per draft shows the concerns
missed and the draft's own text of each wrong flag, never the model's
wording. Nothing here calls a draft safe or clean: a draft with nothing found
only had nothing found.
"""

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from enum import StrEnum
from fractions import Fraction
from pathlib import Path

from exposure_check.adapters.ollama import THINK
from exposure_check.core.chunks import NUM_CTX, REPLY_TOKENS
from exposure_check.core.draft import (
    MAX_PASSAGE_LENGTH,
    MAX_PASSAGES_PER_PROPOSAL,
    MAX_PROPOSALS,
    CategoryKey,
    ModelErrorReason,
    NearMiss,
)
from exposure_check.core.draft_read import NotCheckedReason, RefusalReason
from exposure_check_dev.eval_answers import Concern
from exposure_check_dev.eval_run import RUN_SETTINGS, EvalDraft, RunSetting
from exposure_check_dev.eval_scoring import (
    MAX_SECONDS_PER_1000_WORDS,
    MAX_WRONG_FLAGS_PER_1000_WORDS,
    MIN_RECALL,
    DraftScore,
    Gates,
    RunScore,
    mean,
)


def render_header(directory: Path, drafts: Sequence[EvalDraft], prompt_sha256: str) -> str:
    """What was measured, and with which settings."""
    concerns = sum(len(d.answer.concerns) for d in drafts)
    words = sum(len(d.text.split()) for d in drafts)
    runs = "; ".join(
        f"run {s.number} temperature {s.sampling.temperature:g} seed {s.sampling.seed}"
        for s in RUN_SETTINGS
    )
    return "\n".join(
        [
            f"Draft evals: {len(drafts)} drafts, {concerns} concerns, {words:,} words,"
            f" from {directory}",
            f"Prompt SHA-256: {prompt_sha256}",
            f"Settings: num_ctx {NUM_CTX}, num_predict {REPLY_TOKENS},"
            f" think {json.dumps(THINK)}; {runs}",
            f"Caps: {MAX_PROPOSALS} proposals a reply, {MAX_PASSAGES_PER_PROPOSAL} passages a"
            f" proposal, {MAX_PASSAGE_LENGTH} characters a passage",
            "Speed is wall time on this machine, model loading included.",
        ]
    )


def render_model(
    model: str, runs: Sequence[tuple[RunSetting, RunScore]], gates: Gates, *, details: bool
) -> str:
    """Every run of one model, the runs combined, and the gates."""
    lines = [f"Model {model}"]
    for setting, run in runs:
        lines.extend(_run_lines(setting, run, details=details))
    scores = [run for _, run in runs]
    lines.extend(_combined_lines(scores))
    lines.extend(_gate_lines(gates))
    return "\n".join(lines)


def _run_lines(setting: RunSetting, run: RunScore, *, details: bool) -> list[str]:
    sampling = setting.sampling
    lines = [
        f"  Run {setting.number} (temperature {sampling.temperature:g}, seed {sampling.seed}):",
        f"    Recall: {_percent(run.recall)} ({run.found} of {run.concerns} concerns found)",
        f"    Category matched: {_percent(run.category_match)} of concerns found",
        f"    Recall by expected category: {_by_category(run)}",
        f"    Wrong flags: {_rate(run.wrong_flags_per_1000_words)} per 1,000 words"
        f" ({run.wrong_flags} in {run.counted_words:,} words counted)",
        f"    Speed: {run.seconds_per_1000_words:.1f} s per 1,000 words"
        f" ({run.seconds:.1f} s for {run.words:,} words)",
        f"    Drafts that count as not checked: {run.unchecked_drafts}",
        f"    Drafts refused: {_counts(run.refusals(), RefusalReason)}",
        f"    Chunks not checked: {_counts(run.not_checked(), NotCheckedReason)}",
        f"    Model errors: {_counts(run.model_errors(), ModelErrorReason)}",
        f"    Proposals lost to a passage not in the draft, by the one change that would have"
        f" kept them: {_counts(run.near_misses(), NearMiss)}",
    ]
    if details:
        for draft in run.drafts:
            lines.extend(_draft_lines(draft))
    return lines


def _by_category(run: RunScore) -> str:
    """Found over expected for each category, so a kind of concern that is never found shows."""
    found, total = run.found_by_category(), run.concerns_by_category()
    return ", ".join(f"{key.value} {found[key]} of {total[key]}" for key in CategoryKey)


def _draft_lines(draft: DraftScore) -> list[str]:
    state = "" if draft.checked else ", counts as not checked"
    lines = [
        f"    {draft.name}: {draft.found} of {draft.concerns} found,"
        f" {draft.wrong_flags} wrong flags, {draft.seconds:.1f} s{state}"
    ]
    lines.extend(f"      Missed ({c.category.key}): {_concern_text(c)}" for c in draft.missed)
    for finding in draft.wrong:
        # The draft's own text at each passage's first place, never the model's words.
        texts = " + ".join(json.dumps(p.text, ensure_ascii=False) for p in finding.passages)
        lines.append(f"      Wrong flag ({finding.category.key}): {texts}")
    return lines


def _concern_text(concern: Concern) -> str:
    return " + ".join(json.dumps(span.text, ensure_ascii=False) for span in concern.spans)


def _combined_lines(runs: Sequence[RunScore]) -> list[str]:
    recall = [run.recall for run in runs]
    match = [run.category_match for run in runs]
    rates = [run.wrong_flags_per_1000_words for run in runs]
    speeds = [run.seconds_per_1000_words for run in runs]
    measured_matches = [m for m in match if m is not None]
    return [
        f"  Combined over {len(runs)} runs:",
        f"    Recall: worst {_percent(min(recall))}, mean {_percent(mean(recall))}",
        "    Category matched: worst"
        f" {_percent(min(measured_matches) if measured_matches else None)},"
        f" mean {_percent(mean(match))}",
        f"    Wrong flags per 1,000 words: worst {_rate(_worst_rate(rates))},"
        f" mean {_rate(mean(rates))}",
        f"    Seconds per 1,000 words: worst {max(speeds):.1f}, mean {mean(speeds) or 0:.1f}",
    ]


def _worst_rate(rates: Sequence[Fraction | None]) -> Fraction | None:
    return None if None in rates else max(r for r in rates if r is not None)


def _gate_lines(gates: Gates) -> list[str]:
    return [
        "  Gates, judged on the worst run:",
        f"    Recall at least {_percent(MIN_RECALL)}:"
        f" {_verdict(gates.recall.passed, _percent(gates.recall.worst))}",
        f"    Wrong flags at most {_rate(MAX_WRONG_FLAGS_PER_1000_WORDS)} per 1,000 words:"
        f" {_verdict(gates.wrong_flags.passed, _rate(gates.wrong_flags.worst))}",
        f"    Speed under {MAX_SECONDS_PER_1000_WORDS:.0f} s per 1,000 words:"
        f" {_verdict(gates.speed.passed, _seconds(gates.speed.worst))}",
    ]


def _verdict(passed: bool, worst: str) -> str:
    return f"{'pass' if passed else 'fail'} (worst {worst})"


def _percent(value: Fraction | float | None) -> str:
    return "n/a" if value is None else f"{float(value) * 100:.1f}%"


def _rate(value: Fraction | float | None) -> str:
    # n/a when no draft's words could be counted: the rate is unknown, not 0.
    return "n/a" if value is None else f"{float(value):.2f}"


def _seconds(value: Fraction | float | None) -> str:
    return "n/a" if value is None else f"{float(value):.1f} s"


def _counts[E: StrEnum](counts: Counter[E], reasons: Iterable[E]) -> str:
    """Every reason with its count, 0 included, so a reason that never happened shows so."""
    return ", ".join(f"{reason.value} {counts[reason]}" for reason in reasons)
