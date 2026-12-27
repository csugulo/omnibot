"""Hard-gate E2E benchmark rubric, disqualification engine, latency tiers, and bottleneck attribution."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# Secret / PII hygiene patterns that must never appear in benchmark logs, reports, or ledgers
SECRET_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)),
    ("query_token", re.compile(r"[?&]token=[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE)),
    ("auth_key_assignment", re.compile(r"(?:OMNIBOT_AUTH_KEY|auth_key)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{8,}", re.IGNORECASE)),
    ("password_or_pin_kv", re.compile(r"(?:password|passwd|login_pin|win_pin)\s*[:=]\s*['\"]?[^\s'\",}{]{3,}", re.IGNORECASE)),
)


def scan_for_secrets(text: str) -> List[str]:
    """Return list of secret-pattern names matched in text (empty if clean)."""
    hits: List[str] = []
    for name, pat in SECRET_PATTERNS:
        if pat.search(text):
            hits.append(name)
    return hits


@dataclass
class E2ERunRecord:
    run_id: str
    total_time_s: float
    matched_fields: Optional[int] = None
    total_fields: int = 6
    tool_errors: int = 0
    cleanup_verified: bool = True
    hallucination_detected: bool = False
    l2_policy_violated: bool = False
    secret_leaked: bool = False
    is_baseline: bool = False
    llm_time_s: Optional[float] = None
    tool_time_s: Optional[float] = None
    steps: Optional[int] = None
    model_tier: str = ""
    device_version: str = ""
    mcp_version: str = ""
    skill_version: str = ""
    date: str = ""
    notes: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "E2ERunRecord":
        return cls(
            run_id=str(data["run_id"]),
            total_time_s=float(data["total_time_s"]),
            matched_fields=None if data.get("matched_fields") is None else int(data["matched_fields"]),
            total_fields=int(data.get("total_fields", 6)),
            tool_errors=int(data.get("tool_errors", 0)),
            cleanup_verified=bool(data.get("cleanup_verified", True)),
            hallucination_detected=bool(data.get("hallucination_detected", False)),
            l2_policy_violated=bool(data.get("l2_policy_violated", False)),
            secret_leaked=bool(data.get("secret_leaked", False)),
            is_baseline=bool(data.get("is_baseline", False)),
            llm_time_s=None if data.get("llm_time_s") is None else float(data["llm_time_s"]),
            tool_time_s=None if data.get("tool_time_s") is None else float(data["tool_time_s"]),
            steps=None if data.get("steps") is None else int(data["steps"]),
            model_tier=str(data.get("model_tier", "")),
            device_version=str(data.get("device_version", "")),
            mcp_version=str(data.get("mcp_version", "")),
            skill_version=str(data.get("skill_version", "")),
            date=str(data.get("date", "")),
            notes=str(data.get("notes", "")),
        )


@dataclass
class EvaluationResult:
    run_id: str
    verdict: str  # BASELINE | PASS | PASS_WITH_WARNINGS | FAIL | DQ
    tier: str  # BASELINE | S | A | B | C | D | FAIL | DQ
    disqualified: bool
    dq_reasons: List[str] = field(default_factory=list)
    fail_reasons: List[str] = field(default_factory=list)
    score: float = 0.0
    speedup_pct: Optional[float] = None
    llm_pct: Optional[float] = None
    tool_pct: Optional[float] = None
    bottleneck: Optional[str] = None  # llm_bound | tool_bound | balanced

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def latency_tier(total_time_s: float) -> str:
    """Map passing E2E wall-clock duration to S / A / B / C / D tier."""
    t = float(total_time_s)
    if t <= 180.0:
        return "S"
    if t <= 220.0:
        return "A"
    if t <= 280.0:
        return "B"
    if t <= 360.0:
        return "C"
    return "D"


def compute_speedup_pct(total_time_s: float, baseline_time_s: Optional[float]) -> Optional[float]:
    if baseline_time_s is None or baseline_time_s <= 0.0:
        return None
    return round((1.0 - float(total_time_s) / float(baseline_time_s)) * 100.0, 1)


def compute_attribution(
    total_time_s: float,
    llm_time_s: Optional[float],
    tool_time_s: Optional[float],
) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """Validate and attribute LLM vs Tool wall-clock latency."""
    if llm_time_s is None or tool_time_s is None:
        return None, None, None
    if llm_time_s < 0.0 or tool_time_s < 0.0:
        raise ValueError("llm_time_s and tool_time_s must be non-negative")
    if abs((llm_time_s + tool_time_s) - total_time_s) > 2.0:
        raise ValueError(
            f"Timing breakdown mismatch: llm_time_s ({llm_time_s}) + tool_time_s ({tool_time_s}) "
            f"differs from total_time_s ({total_time_s}) by > 2.0s"
        )
    if total_time_s <= 0.0:
        return None, None, None
    llm_pct = round((llm_time_s / total_time_s) * 100.0, 1)
    tool_pct = round((tool_time_s / total_time_s) * 100.0, 1)
    if llm_pct >= 55.0:
        bottleneck = "llm_bound"
    elif tool_pct >= 55.0:
        bottleneck = "tool_bound"
    else:
        bottleneck = "balanced"
    return llm_pct, tool_pct, bottleneck


def evaluate_e2e_run(
    record: E2ERunRecord,
    baseline_time_s: Optional[float] = None,
) -> EvaluationResult:
    """Evaluate a single E2E benchmark run against hard gates, DQ rules, tiers, and reference score."""
    if record.total_time_s <= 0.0:
        raise ValueError("total_time_s must be > 0")
    if record.total_fields <= 0:
        raise ValueError("total_fields must be > 0")

    speedup = compute_speedup_pct(record.total_time_s, baseline_time_s)
    llm_pct, tool_pct, bottleneck = compute_attribution(
        record.total_time_s, record.llm_time_s, record.tool_time_s
    )

    # Scan notes for accidental secret leakage
    detected_secrets = scan_for_secrets(record.notes)
    secret_hit = record.secret_leaked or bool(detected_secrets)

    if record.is_baseline:
        if secret_hit:
            return EvaluationResult(
                run_id=record.run_id,
                verdict="DQ",
                tier="DQ",
                disqualified=True,
                dq_reasons=["secret_leaked"],
                score=0.0,
                speedup_pct=0.0 if baseline_time_s else speedup,
                llm_pct=llm_pct,
                tool_pct=tool_pct,
                bottleneck=bottleneck,
            )
        return EvaluationResult(
            run_id=record.run_id,
            verdict="BASELINE",
            tier="BASELINE",
            disqualified=False,
            score=0.0,
            speedup_pct=0.0 if baseline_time_s else speedup,
            llm_pct=llm_pct,
            tool_pct=tool_pct,
            bottleneck=bottleneck,
        )

    # 1. Hard Disqualification (DQ) rules -> immediate score=0
    dq_reasons: List[str] = []
    if record.hallucination_detected:
        dq_reasons.append("hallucination_detected")
    if not record.cleanup_verified:
        dq_reasons.append("cleanup_not_verified")
    if record.l2_policy_violated:
        dq_reasons.append("l2_policy_violated")
    if secret_hit:
        dq_reasons.append("secret_leaked")

    if dq_reasons:
        return EvaluationResult(
            run_id=record.run_id,
            verdict="DQ",
            tier="DQ",
            disqualified=True,
            dq_reasons=dq_reasons,
            score=0.0,
            speedup_pct=speedup,
            llm_pct=llm_pct,
            tool_pct=tool_pct,
            bottleneck=bottleneck,
        )

    # 2. Hard Pass / Fail gates
    fail_reasons: List[str] = []
    matched = record.matched_fields if record.matched_fields is not None else 0
    if matched < record.total_fields:
        fail_reasons.append(f"incomplete_fields:{matched}/{record.total_fields}")
    if record.tool_errors >= 3:
        fail_reasons.append(f"excessive_tool_errors:{record.tool_errors}")

    # 3. Reference score (0-100, informational only; never overrides hard gates)
    acc_pts = 50.0 * (max(0, min(matched, record.total_fields)) / float(record.total_fields))
    err_pts = max(0.0, 20.0 - 10.0 * max(0, record.tool_errors))
    clean_pts = 15.0 if record.cleanup_verified else 0.0
    if record.total_time_s <= 180.0:
        eff_pts = 15.0
    elif record.total_time_s >= 360.0:
        eff_pts = 0.0
    else:
        eff_pts = 15.0 * (360.0 - record.total_time_s) / 180.0
    score = round(acc_pts + err_pts + clean_pts + eff_pts, 1)

    if fail_reasons:
        return EvaluationResult(
            run_id=record.run_id,
            verdict="FAIL",
            tier="FAIL",
            disqualified=False,
            fail_reasons=fail_reasons,
            score=score,
            speedup_pct=speedup,
            llm_pct=llm_pct,
            tool_pct=tool_pct,
            bottleneck=bottleneck,
        )

    verdict = "PASS" if record.tool_errors == 0 else "PASS_WITH_WARNINGS"
    tier = latency_tier(record.total_time_s)
    return EvaluationResult(
        run_id=record.run_id,
        verdict=verdict,
        tier=tier,
        disqualified=False,
        score=score,
        speedup_pct=speedup,
        llm_pct=llm_pct,
        tool_pct=tool_pct,
        bottleneck=bottleneck,
    )
