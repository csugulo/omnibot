"""Benchmark baseline ledger validator (schema, rubric recalculation, privacy scan) and Markdown renderer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .rubric import E2ERunRecord, EvaluationResult, evaluate_e2e_run, scan_for_secrets

DEFAULT_LEDGER_PATH = Path(__file__).resolve().parent.parent / "results" / "baseline_ledger.json"


def load_ledger(path: Path = DEFAULT_LEDGER_PATH) -> Dict[str, Any]:
    raw_text = path.read_text(encoding="utf-8")
    secret_hits = scan_for_secrets(raw_text)
    if secret_hits:
        raise ValueError(f"Secret pattern(s) detected in ledger {path}: {secret_hits}")
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Ledger root must be a JSON object")
    return data


def validate_ledger(path: Path = DEFAULT_LEDGER_PATH) -> Tuple[List[str], List[EvaluationResult]]:
    """Validate schema, secret hygiene, and rubric recalculation consistency.

    Returns (errors, evaluations). Empty errors list means 100% valid.
    """
    errors: List[str] = []
    evals: List[EvaluationResult] = []

    try:
        data = load_ledger(path)
    except Exception as exc:
        return [str(exc)], []

    for req_key in ("schema_version", "task_id", "baseline_run_id", "e2e_runs"):
        if req_key not in data:
            errors.append(f"Missing top-level field '{req_key}'")

    runs = data.get("e2e_runs")
    if not isinstance(runs, list) or not runs:
        errors.append("'e2e_runs' must be a non-empty list")
        return errors, evals

    baseline_id = str(data.get("baseline_run_id", "baseline"))
    baseline_time_s: Optional[float] = None
    seen_ids = set()
    for item in runs:
        if not isinstance(item, dict) or "run_id" not in item:
            errors.append("Every entry in e2e_runs must be an object with 'run_id'")
            continue
        rid = str(item["run_id"])
        if rid in seen_ids:
            errors.append(f"Duplicate run_id '{rid}'")
        seen_ids.add(rid)
        if rid == baseline_id:
            baseline_time_s = float(item["total_time_s"])

    if baseline_time_s is None:
        errors.append(f"baseline_run_id '{baseline_id}' not found in e2e_runs")

    for idx, item in enumerate(runs):
        if not isinstance(item, dict):
            continue
        try:
            rec = E2ERunRecord.from_dict(item)
            ev = evaluate_e2e_run(rec, baseline_time_s=baseline_time_s)
            evals.append(ev)
        except Exception as exc:
            errors.append(f"e2e_runs[{idx}] ({item.get('run_id')}): {exc}")
            continue

        rec_verdict = item.get("recorded_verdict")
        if rec_verdict is not None and rec_verdict != ev.verdict:
            errors.append(
                f"{rec.run_id}: recorded_verdict={rec_verdict!r} != computed {ev.verdict!r}"
            )
        rec_tier = item.get("recorded_tier")
        if rec_tier is not None and rec_tier != ev.tier:
            errors.append(
                f"{rec.run_id}: recorded_tier={rec_tier!r} != computed {ev.tier!r}"
            )
        rec_sp = item.get("recorded_speedup_pct")
        if rec_sp is not None and ev.speedup_pct is not None:
            if abs(float(rec_sp) - ev.speedup_pct) > 0.15:
                errors.append(
                    f"{rec.run_id}: recorded_speedup_pct={rec_sp} != computed {ev.speedup_pct}"
                )

    return errors, evals


def render_markdown_table(path: Path = DEFAULT_LEDGER_PATH) -> str:
    """Render a concise dual-audience Markdown summary table from a validated ledger."""
    errors, evals = validate_ledger(path)
    if errors:
        raise ValueError("Cannot render invalid ledger: " + "; ".join(errors))
    data = load_ledger(path)
    by_id = {ev.run_id: ev for ev in evals}

    lines = [
        f"### E2E Benchmark Ledger (`{data.get('task_id')}`)",
        "",
        "| Run | Model Tier | Stack (Device/MCP/Skill) | Time (s) | Speedup | Fields | Errors | Verdict (Tier) | Bottleneck |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for item in data["e2e_runs"]:
        rid = str(item["run_id"])
        ev = by_id[rid]
        stack = f"{item.get('device_version', '-')}/{item.get('mcp_version', '-')}/{item.get('skill_version', '-')}"
        sp = f"-{ev.speedup_pct:.1f}%" if (ev.speedup_pct is not None and ev.speedup_pct > 0) else "—"
        matched = item.get("matched_fields")
        total_f = item.get("total_fields", 6)
        fields_str = f"{matched}/{total_f}" if matched is not None else "—"
        verdict_str = ev.verdict if ev.verdict == ev.tier else f"{ev.verdict} ({ev.tier})"
        bn = (
            f"{ev.bottleneck} ({ev.llm_pct:.1f}% LLM / {ev.tool_pct:.1f}% Tool)"
            if ev.bottleneck and ev.llm_pct is not None and ev.tool_pct is not None
            else "—"
        )
        lines.append(
            f"| `{rid}` | {item.get('model_tier', '-')} | `{stack}` | `{item['total_time_s']:.1f}` | {sp} | {fields_str} | {item.get('tool_errors', 0)} | **{verdict_str}** | {bn} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate or render OmniBot-Pi benchmark ledger")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate schema, rubric consistency, and secret hygiene")
    p_val.add_argument("path", nargs="?", type=Path, default=DEFAULT_LEDGER_PATH)

    p_md = sub.add_parser("render-md", help="Render Markdown benchmark evolution table")
    p_md.add_argument("path", nargs="?", type=Path, default=DEFAULT_LEDGER_PATH)

    args = parser.parse_args(argv)
    if args.cmd == "validate":
        errors, evals = validate_ledger(args.path)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"LEDGER_VALID: {len(evals)} run(s) verified in {args.path}")
        return 0
    if args.cmd == "render-md":
        print(render_markdown_table(args.path), end="")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
