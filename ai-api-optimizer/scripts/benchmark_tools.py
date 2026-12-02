#!/usr/bin/env python3
"""Offline cost planning, Promptfoo normalization, and conservative selection.

Python standard library only. Never calls a model or enforces a provider budget.
See references/benchmark-tools.md for the input contracts and limitations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any


def obj(value: Any, where: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object")
    return value


def text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: expected a nonempty string")
    return value


def boolean(value: Any, where: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{where}: expected a boolean")
    return value


def number(value: Any, where: str, *, nullable: bool = False) -> float | None:
    if value is None and nullable:
        return None
    if type(value) not in (int, float):
        raise ValueError(f"{where}: expected a finite nonnegative number")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError(f"{where}: number is out of range") from None
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{where}: expected a finite nonnegative number")
    return result


def integer(value: Any, where: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{where}: expected an integer >= {minimum}")
    return value


def sequence(value: Any, where: str, *, nonempty: bool = True) -> list:
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"{where}: expected {'a nonempty' if nonempty else 'a'} list")
    return value


def unique_strings(value: Any, where: str) -> list[str]:
    items = [text(x, where) for x in sequence(value, where)]
    if len(set(items)) != len(items):
        raise ValueError(f"{where}: duplicate values")
    return items


def finite_sum(values: list[float], where: str) -> float:
    try:
        result = math.fsum(values)
    except OverflowError:
        raise ValueError(f"{where}: total is out of range") from None
    return number(result, where)


def build_plan(data: dict) -> dict:
    """Estimate conservative cost from bounded calls; never execute the plan."""
    data = obj(data, "plan")
    if data.get("currency", "USD") != "USD":
        raise ValueError("Cost plans use USD; convert other currencies using a dated rate before planning")
    budget = number(data.get("budget_usd"), "budget_usd")
    reserve = number(data.get("reserve_usd"), "reserve_usd")
    external = number(data.get("external_cost_bound_usd", 0), "external_cost_bound_usd")
    candidates = {}
    for candidate in sequence(data.get("candidates"), "candidates"):
        candidate = obj(candidate, "candidate")
        cid = text(candidate.get("id"), "candidate.id")
        if cid in candidates:
            raise ValueError(f"Duplicate candidate id: {cid}")
        overhead = number(candidate.get("per_task_overhead_usd"), f"{cid}.per_task_overhead_usd")
        costs = {"inference": [], "grader": []}
        calls_count = 0
        names = set()
        for call in sequence(candidate.get("calls"), f"{cid}.calls", nonempty=False):
            call = obj(call, f"{cid}.call")
            name = text(call.get("name"), "call.name")
            if name in names:
                raise ValueError(f"{cid}: duplicate call name {name}")
            names.add(name)
            role = call.get("role")
            if role not in costs:
                raise ValueError(f"{cid}/{name}: role must be inference or grader")
            count = integer(call.get("count"), f"{name}.count", minimum=1)
            attempts = integer(call.get("max_attempts"), f"{name}.max_attempts", minimum=1)
            if "bound_usd_per_attempt" in call:
                token_fields = ("input_tokens_cap", "output_tokens_cap", "input_usd_per_million",
                                "output_usd_per_million", "fixed_usd_per_attempt")
                if any(key in call for key in token_fields):
                    raise ValueError(f"{name}: use either bound_usd_per_attempt or token/fixed fields")
                per_attempt = number(call["bound_usd_per_attempt"], f"{name}.bound_usd_per_attempt")
            else:
                inputs = integer(call.get("input_tokens_cap"), f"{name}.input_tokens_cap")
                outputs = integer(call.get("output_tokens_cap"), f"{name}.output_tokens_cap")
                input_price = number(call.get("input_usd_per_million"), f"{name}.input_usd_per_million")
                output_price = number(call.get("output_usd_per_million"), f"{name}.output_usd_per_million")
                fixed = number(call.get("fixed_usd_per_attempt"), f"{name}.fixed_usd_per_attempt")
                per_attempt = finite_sum([inputs / 1e6 * input_price,
                                          outputs / 1e6 * output_price, fixed], f"{name}.bound")
            cost = number(per_attempt * count * attempts, f"{name}.total")
            costs[role].append(cost)
            calls_count += count * attempts
        candidates[cid] = {
            "inference_usd_per_task": finite_sum([overhead] + costs["inference"], cid),
            "grader_usd_per_task": finite_sum(costs["grader"], cid),
            "max_calls_per_task": calls_count,
        }
    stages = []
    stage_names = set()
    for stage in sequence(data.get("stages"), "stages"):
        stage = obj(stage, "stage")
        name = text(stage.get("name"), "stage.name")
        if name in stage_names:
            raise ValueError(f"Duplicate stage name: {name}")
        stage_names.add(name)
        cases = integer(stage.get("cases"), f"{name}.cases", minimum=1)
        repeats = integer(stage.get("repeats"), f"{name}.repeats", minimum=1)
        ids = unique_strings(stage.get("candidate_ids"), f"{name}.candidate_ids")
        if any(cid not in candidates for cid in ids):
            raise ValueError(f"{name}: unknown candidate id")
        tasks = cases * repeats
        inference = finite_sum([candidates[cid]["inference_usd_per_task"] * tasks for cid in ids], name)
        grading = finite_sum([candidates[cid]["grader_usd_per_task"] * tasks for cid in ids], name)
        stages.append({"name": name, "cases": cases, "repeats": repeats,
                       "candidate_ids": ids, "task_attempts": tasks * len(ids),
                       "max_model_calls": tasks * sum(candidates[cid]["max_calls_per_task"] for cid in ids),
                       "inference_bound_usd": inference, "grader_bound_usd": grading,
                       "total_bound_usd": finite_sum([inference, grading], name)})
    bound = finite_sum([external] + [stage["total_bound_usd"] for stage in stages], "plan total")
    within = finite_sum([bound, reserve], "budget comparison") <= budget
    return {
        "schema_version": 1, "kind": "offline_cost_plan", "budget_usd": budget,
        "reserve_usd": reserve, "external_cost_bound_usd": external,
        "total_bound_usd": bound, "total_with_reserve_usd": finite_sum([bound, reserve], "total reserve"),
        "within_budget": within, "exceeds_budget": not within,
        "candidates": candidates, "stages": stages,
        "execution": "No API calls executed.",
        "limitations": [
            "This is an estimate, not an enforced spending cap. Accuracy depends on complete call paths, valid prices, and enforced token/attempt bounds.",
            "Include all retries, graders, fallbacks, tools, multimodal charges, and exploration costs. A rejected or cancelled request may still be billed.",
            "Reserve is headroom, not permission to exceed the user's spending scope.",
        ],
    }


REQUIRED_ROW_FIELDS = ("candidate_id", "case_id", "repeat", "phase", "success", "error",
                       "critical_failure", "latency_ms", "cost_usd", "evaluation_cost_usd",
                       "evaluation_cache_hit", "cost_source")


def validate_rows(rows: list[dict]) -> list[dict]:
    sequence(rows, "rows")
    seen = set()
    for index, row in enumerate(rows):
        obj(row, f"row {index}")
        missing = [key for key in REQUIRED_ROW_FIELDS if key not in row]
        if missing:
            raise ValueError(f"row {index}: missing {', '.join(missing)}")
        for key in ("candidate_id", "case_id", "phase", "cost_source"):
            text(row[key], f"row {index}.{key}")
        integer(row["repeat"], f"row {index}.repeat")
        for key in ("success", "error", "critical_failure", "evaluation_cache_hit"):
            boolean(row[key], f"row {index}.{key}")
        for key in ("latency_ms", "cost_usd", "evaluation_cost_usd"):
            number(row[key], f"row {index}.{key}", nullable=True)
        if "ttft_ms" in row:
            number(row["ttft_ms"], f"row {index}.ttft_ms", nullable=True)
        if "incurred_inference_cost_usd" in row:
            number(row["incurred_inference_cost_usd"], f"row {index}.incurred_inference_cost_usd", nullable=True)
        if row.get("evidence_kind", "unknown") not in ("live", "synthetic", "unknown"):
            raise ValueError(f"row {index}.evidence_kind: expected live, synthetic, or unknown")
        if "measurement_mode" in row:
            text(row["measurement_mode"], f"row {index}.measurement_mode")
            if row["measurement_mode"].lower() in ("synthetic", "fixture", "mock", "simulation", "dry-run", "dry_run") and row.get("evidence_kind") == "live":
                raise ValueError(f"row {index}: synthetic measurement mode conflicts with live evidence")
        if "slices" in row:
            for value in sequence(row["slices"], f"row {index}.slices", nonempty=False):
                text(value, f"row {index}.slices")
        if row["success"] and (row["error"] or row["critical_failure"]):
            raise ValueError(f"row {index}: success conflicts with error/critical_failure")
        identity = (row["candidate_id"], row["case_id"], row["repeat"], row["phase"])
        if identity in seen:
            raise ValueError(f"Duplicate candidate/case/repeat/phase: {identity}")
        seen.add(identity)
    return rows


def has_grader_error(grading: Any) -> bool:
    if not isinstance(grading, dict):
        return False
    metadata = grading.get("metadata") or {}
    if isinstance(metadata, dict) and metadata.get("graderError") is True:
        return True
    return any(has_grader_error(item) for item in (grading.get("componentResults") or []))


def normalize_promptfoo(data: dict, phase: str, evidence_kind: str = "unknown") -> list[dict]:
    """Read explicitly supported Promptfoo export summaries (versions 2 and 3)."""
    data = obj(data, "Promptfoo export")
    text(phase, "phase")
    if evidence_kind not in ("live", "synthetic", "unknown"):
        raise ValueError("evidence_kind must be live, synthetic, or unknown")
    summary = obj(data.get("results"), "Promptfoo export.results")
    version = summary.get("version")
    if type(version) is not int or version not in (2, 3):
        raise ValueError(f"Unsupported Promptfoo summary version: {version!r}; inspect its schema first")
    raw_rows = sequence(summary.get("results"), "Promptfoo results.results")
    stats = obj(summary.get("stats"), "Promptfoo results.stats")
    counts = [integer(stats.get(key), f"stats.{key}") for key in ("successes", "failures", "errors")]
    if sum(counts) != len(raw_rows):
        raise ValueError("Promptfoo stats coverage does not match exported row count")
    normalized = []
    for index, raw in enumerate(raw_rows):
        raw = obj(raw, f"Promptfoo row {index}")
        provider = obj(raw.get("provider"), "provider")
        provider_id = text(provider.get("label") or provider.get("id"), "provider label/id")
        prompt_id = text(raw.get("promptId"), "promptId")
        test = obj(raw.get("testCase"), "testCase")
        variables = obj(raw.get("vars", test.get("vars", {})), "vars")
        test_metadata = obj(test.get("metadata") or {}, "testCase.metadata")
        metadata = dict(obj(raw.get("metadata") or {}, "metadata"))
        response = obj(raw.get("response") or {}, "response")
        response_metadata = obj(response.get("metadata") or {}, "response.metadata")
        # Application telemetry lives on response.metadata; harness telemetry may
        # live on the row. Preserve both, rejecting conflicting accounting.
        for field in ("evaluation_cost_usd", "cost_source", "critical_failure", "ttft_ms", "slices"):
            if field in response_metadata:
                if field in metadata and metadata[field] != response_metadata[field]:
                    raise ValueError(f"Conflicting row/response metadata: {field}")
                metadata[field] = response_metadata[field]
        if "slices" not in metadata and "slices" in test_metadata:
            metadata["slices"] = test_metadata["slices"]
        measurement_mode = response_metadata.get("measurement_mode", metadata.get("measurement_mode"))
        if measurement_mode is not None:
            text(measurement_mode, "response.metadata.measurement_mode")
        synthetic_modes = ("synthetic", "fixture", "mock", "simulation", "dry-run", "dry_run")
        synthetic = measurement_mode is not None and measurement_mode.lower() in synthetic_modes
        synthetic = (synthetic or response_metadata.get("evidence_kind") == "synthetic"
                     or response_metadata.get("synthetic") is True)
        explicit_ids = [value for value in (test_metadata.get("case_id"), variables.get("case_id")) if value is not None]
        if explicit_ids:
            case_id = text(explicit_ids[0], "case_id")
            if any(value != case_id for value in explicit_ids):
                raise ValueError("Conflicting explicit case_id values")
        else:
            payload = json.dumps(variables, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            case_id = "input-" + hashlib.sha256(payload.encode()).hexdigest()[:20]
        repeat = integer(raw.get("repeatIndex", 0), "repeatIndex")
        success = boolean(raw.get("success"), "success")
        reason = integer(raw.get("failureReason"), "failureReason")
        if reason not in (0, 1, 2):
            raise ValueError(f"Unsupported Promptfoo failureReason: {reason}")
        if success and reason != 0:
            raise ValueError("Successful Promptfoo row has a failure reason")
        grader_error = has_grader_error(raw.get("gradingResult"))
        # A failed unclassified row is inconclusive, not a valid quality judgment.
        error = reason == 2 or grader_error or (not success and reason == 0)
        if success and error:
            raise ValueError("Successful Promptfoo row contains a grader error")
        critical = metadata.get("critical_failure", False)
        boolean(critical, "metadata.critical_failure")
        if "critical" in test_metadata:
            critical = critical or (boolean(test_metadata["critical"], "testCase.metadata.critical") and not success)
        cached = boolean(response.get("cached", False), "response.cached")
        cost = raw["cost"] if "cost" in raw else response.get("cost")
        cost = number(cost, "cost", nullable=True)
        row = {
            "candidate_id": f"{provider_id}::{prompt_id}", "case_id": case_id,
            "repeat": repeat, "phase": phase, "success": success,
            "error": error, "critical_failure": critical,
            "latency_ms": number(raw.get("latencyMs"), "latencyMs", nullable=True),
            "cost_usd": cost,
            "evaluation_cost_usd": number(metadata.get("evaluation_cost_usd"), "metadata.evaluation_cost_usd", nullable=True),
            "evaluation_cache_hit": cached,
            "cost_source": text(metadata.get("cost_source", "promptfoo-reported-unverified" if cost is not None else "unknown"), "cost_source"),
            "evidence_kind": "synthetic" if synthetic else evidence_kind,
        }
        if measurement_mode is not None:
            row["measurement_mode"] = measurement_mode
        for name in ("slices", "ttft_ms"):
            if name in metadata:
                row[name] = metadata[name]
        incurred = raw.get("incurredCost", response.get("incurredCost"))
        if incurred is not None:
            row["incurred_inference_cost_usd"] = number(incurred, "incurredCost")
        normalized.append(row)
    if "cacheHits" in stats:
        hits = integer(stats["cacheHits"], "stats.cacheHits")
        if hits != sum(row["evaluation_cache_hit"] for row in normalized):
            raise ValueError("Promptfoo cache-hit stats do not match row cache flags; inspect before live ranking")
    return validate_rows(normalized)


def wilson(passed: int, total: int) -> dict:
    if total == 0:
        return {"lower": None, "upper": None, "confidence": 0.95}
    z = 1.959963984540054
    p = passed / total
    divisor = 1 + z * z / total
    center = (p + z * z / (2 * total)) / divisor
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / divisor
    return {"lower": max(0.0, center - margin), "upper": min(1.0, center + margin), "confidence": 0.95}


def latency_summary(values: list[float]) -> dict:
    if not values:
        return {"samples": 0, "p50_ms": None, "p95_ms": None}
    ordered = sorted(values)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else ordered[middle - 1] + (ordered[middle] - ordered[middle - 1]) / 2
    return {"samples": len(ordered), "p50_ms": median,
            "p95_ms": ordered[math.ceil(0.95 * len(ordered)) - 1]}


def summarize(rows: list[dict], phase: str, *, min_cases: int = 30,
              min_success: float = 0.95, max_error: float = 0.02,
              max_p95_ms: float | None = None, quality_gate: str = "wilson",
              monthly_tasks: int | None = None, expected_coverage: dict | None = None) -> dict:
    validate_rows(rows)
    text(phase, "phase")
    integer(min_cases, "min_cases", minimum=1)
    for label, value in (("min_success", min_success), ("max_error", max_error)):
        number(value, label)
        if value > 1:
            raise ValueError(f"{label}: expected a value between 0 and 1")
    number(max_p95_ms, "max_p95_ms", nullable=True)
    if quality_gate not in ("wilson", "observed-case"):
        raise ValueError("quality_gate must be wilson or observed-case")
    if monthly_tasks is not None:
        integer(monthly_tasks, "monthly_tasks")
    selected = [row for row in rows if row["phase"] == phase]
    if not selected:
        raise ValueError(f"No results for phase {phase!r}")
    grouped = {}
    for row in selected:
        grouped.setdefault(row["candidate_id"], []).append(row)
    if expected_coverage is None:
        expected = {(row["case_id"], row["repeat"]) for row in selected}
        expected_candidates = set(grouped)
        coverage_basis = "observed_union_only"
    else:
        manifest = obj(expected_coverage, "expected_coverage")
        expected_candidates = set(unique_strings(manifest.get("candidate_ids"), "expected_coverage.candidate_ids"))
        expected = set()
        for case in sequence(manifest.get("cases"), "expected_coverage.cases"):
            case = obj(case, "expected_coverage.case")
            pair = (text(case.get("case_id"), "expected_coverage.case_id"),
                    integer(case.get("repeat"), "expected_coverage.repeat"))
            if pair in expected:
                raise ValueError("Duplicate case/repeat in expected coverage")
            expected.add(pair)
        if set(grouped) - expected_candidates:
            raise ValueError("Observed candidates are absent from expected-coverage manifest")
        coverage_basis = "explicit_manifest"
    missing_candidates = sorted(expected_candidates - set(grouped))
    candidates = []
    for cid, items in sorted(grouped.items()):
        cases = {}
        for row in items:
            cases.setdefault(row["case_id"], []).append(row)
        successes = sum(row["success"] for row in items)
        errors = sum(row["error"] for row in items)
        critical = sum(row["critical_failure"] for row in items)
        all_passed = sum(all(row["success"] for row in group) for group in cases.values())
        confidence = wilson(all_passed, len(cases))
        case_rate = all_passed / len(cases)
        known_costs = [row["cost_usd"] for row in items if row["cost_usd"] is not None]
        known_eval = [row["evaluation_cost_usd"] for row in items if row["evaluation_cost_usd"] is not None]
        known_sum = finite_sum(known_costs, f"{cid}.cost")
        complete_cost = len(known_costs) == len(items)
        total_cost = known_sum if complete_cost else None
        per_success = total_cost / successes if total_cost is not None and successes else None
        per_attempt = total_cost / len(items) if total_cost is not None else None
        fresh = [row for row in items if not row["evaluation_cache_hit"]]
        latency = latency_summary([row["latency_ms"] for row in fresh if row["latency_ms"] is not None])
        ttft = latency_summary([row["ttft_ms"] for row in fresh if row.get("ttft_ms") is not None])
        coverage = {(row["case_id"], row["repeat"]) for row in items}
        reasons = []
        warnings = []
        evidence = {kind: sum(row.get("evidence_kind", "unknown") == kind for row in items)
                    for kind in ("live", "synthetic", "unknown")}
        if evidence["synthetic"]:
            reasons.append("synthetic_evidence")
        if evidence["unknown"]:
            reasons.append("unverified_evidence_kind")
        if missing_candidates:
            reasons.append("missing_expected_candidates")
        if coverage != expected:
            reasons.append("incomplete_comparable_coverage")
        if len(cases) < min_cases:
            reasons.append("insufficient_independent_cases")
        measured_quality = confidence["lower"] if quality_gate == "wilson" else case_rate
        if measured_quality < min_success:
            reasons.append("quality_gate_failed")
        if errors / len(items) > max_error:
            reasons.append("error_rate_gate_failed")
        if critical:
            reasons.append("critical_failures")
        if len(fresh) != len(items):
            reasons.append("evaluation_cache_replay")
        if not complete_cost:
            reasons.append("unknown_deployment_cost")
        if not successes:
            reasons.append("no_successful_tasks")
        if max_p95_ms is not None:
            if latency["samples"] != len(items):
                reasons.append("missing_required_latency")
            elif latency["p95_ms"] > max_p95_ms:
                reasons.append("latency_gate_failed")
        if latency["samples"] < 20:
            warnings.append("Fewer than 20 fresh latency samples; p95 is exploratory.")
        if latency["samples"] != len(items):
            warnings.append("Latency coverage is incomplete or includes cache replays; measured quantiles cover fresh known durations only.")
        if len(cases) < 30:
            warnings.append("Small independent-case sample; results are exploratory.")
        if len(known_eval) != len(items):
            warnings.append("Evaluation-only overhead is not fully accounted for; it is not assumed to be free.")
        if any(row["cost_source"] == "promptfoo-reported-unverified" for row in items):
            warnings.append("Promptfoo-reported cost needs reconciliation with current prices and complete application usage.")
        repeats = {len(group) for group in cases.values()}
        if len(repeats) != 1:
            warnings.append("Cases have unequal repeat counts; report the repeat design explicitly.")
        slices = {}
        for tag in sorted({tag for row in items for tag in row.get("slices", [])}):
            subset = [row for row in items if tag in row.get("slices", [])]
            slices[tag] = {"attempts": len(subset), "successes": sum(row["success"] for row in subset),
                           "errors": sum(row["error"] for row in subset),
                           "critical_failures": sum(row["critical_failure"] for row in subset)}
        candidates.append({
            "candidate_id": cid, "attempts": len(items), "successes": successes,
            "quality_failures": len(items) - successes - errors, "errors": errors,
            "attempt_success_rate": successes / len(items), "error_rate": errors / len(items),
            "critical_failures": critical, "independent_cases": len(cases),
            "cases_passing_all_repeats": all_passed, "case_all_repeats_pass_rate": case_rate,
            "case_pass_wilson_95": confidence, "quality_gate_value": measured_quality,
            "coverage_complete": coverage == expected, "missing_case_repeat_pairs": len(expected - coverage),
            "unexpected_case_repeat_pairs": len(coverage - expected), "evidence_counts": evidence,
            "evaluation_cache_hits": len(items) - len(fresh), "latency": latency, "ttft": ttft,
            "known_cost_rows": len(known_costs), "unknown_cost_rows": len(items) - len(known_costs),
            "known_deployment_cost_usd": known_sum, "total_deployment_cost_usd": total_cost,
            "cost_per_attempt_usd": per_attempt, "cost_per_success_usd": per_success,
            "known_evaluation_overhead_usd": finite_sum(known_eval, f"{cid}.evaluation cost"),
            "unknown_evaluation_cost_rows": len(items) - len(known_eval),
            "monthly_cost_for_attempted_tasks_usd": number(per_attempt * monthly_tasks, "monthly attempted cost") if per_attempt is not None and monthly_tasks is not None else None,
            "monthly_cost_for_successful_tasks_usd": number(per_success * monthly_tasks, "monthly successful cost") if per_success is not None and monthly_tasks is not None else None,
            "eligible": not reasons, "ineligible_reasons": reasons, "warnings": warnings, "slices": slices,
        })
    eligible = [candidate for candidate in candidates if candidate["eligible"]]
    def rank(candidate):
        p95 = candidate["latency"]["p95_ms"]
        return (candidate["cost_per_success_usd"], -candidate["quality_gate_value"],
                p95 if p95 is not None else math.inf, candidate["candidate_id"])
    winner = min(eligible, key=rank)["candidate_id"] if eligible else None
    comparable = [candidate for candidate in eligible if candidate["latency"]["samples"] == candidate["attempts"]]
    def dominates(a, b):
        av = (a["cost_per_success_usd"], a["latency"]["p95_ms"], -a["quality_gate_value"])
        bv = (b["cost_per_success_usd"], b["latency"]["p95_ms"], -b["quality_gate_value"])
        return all(x <= y for x, y in zip(av, bv)) and any(x < y for x, y in zip(av, bv))
    frontier = [candidate["candidate_id"] for candidate in comparable
                if not any(dominates(other, candidate) for other in comparable if other is not candidate)]
    return {
        "schema_version": 1, "kind": "offline_benchmark_summary", "phase": phase,
        "gates": {"min_independent_cases": min_cases, "min_success": min_success,
                  "max_error": max_error, "max_p95_ms": max_p95_ms, "quality_gate": quality_gate},
        "expected_case_repeat_pairs": len(expected), "monthly_tasks": monthly_tasks,
        "coverage_basis": coverage_basis, "expected_candidate_count": len(expected_candidates),
        "observed_candidate_count": len(grouped), "missing_expected_candidates": missing_candidates,
        "candidates": candidates, "cheapest_eligible_candidate": winner,
        "pareto_frontier": frontier,
        "warnings": [
            ("Coverage uses an explicit planned manifest; entirely missing candidates block comparison."
             if expected_coverage is not None else
             "Coverage uses only the observed union. Supply an expected-coverage manifest to detect completely missing cases or candidates before accepting a recommendation."),
            "Wilson intervals use independent cases passing every repeat. Repeats are not independent samples; related or synthetic cases can still overstate confidence.",
            "The cheapest eligible result is conditional on the supplied data, prices, gates, and complete task-cost instrumentation; it is not a universal model ranking.",
            "Pareto frontier uses eligible candidates with measured p95, minimizing cost and latency and maximizing the selected quality statistic.",
        ],
    }


def read_json(path: str) -> Any:
    def reject_constant(value):
        raise ValueError(f"Invalid JSON numeric constant: {value}")
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_constant)


def write_json(path: str | None, data: Any) -> None:
    rendered = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="Estimate bounded evaluation cost; make no API calls")
    plan.add_argument("input")
    plan.add_argument("--output")
    convert = commands.add_parser("import-promptfoo", help="Normalize supported Promptfoo JSON exports")
    convert.add_argument("input")
    convert.add_argument("--phase", required=True)
    convert.add_argument("--output", required=True)
    convert.add_argument("--evidence-kind", choices=("live", "synthetic", "unknown"), default="unknown")
    summary = commands.add_parser("summarize", help="Apply coverage, quality, cost, and latency gates")
    summary.add_argument("input")
    summary.add_argument("--phase", required=True)
    summary.add_argument("--output")
    summary.add_argument("--min-cases", type=int, default=30)
    summary.add_argument("--min-success", type=float, default=0.95)
    summary.add_argument("--max-error", type=float, default=0.02)
    summary.add_argument("--max-p95-ms", type=float)
    summary.add_argument("--quality-gate", choices=("wilson", "observed-case"), default="wilson")
    summary.add_argument("--monthly-tasks", type=int)
    summary.add_argument("--expected-coverage")
    summary.add_argument("--require-winner", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            result = build_plan(read_json(args.input))
            write_json(args.output, result)
            if args.output:
                print(f"Estimated bound ${result['total_bound_usd']:.6f}; reserve ${result['reserve_usd']:.6f}; "
                      f"{'within' if result['within_budget'] else 'exceeds'} budget. No calls executed.")
            return 0 if result["within_budget"] else 2
        if args.command == "import-promptfoo":
            rows = normalize_promptfoo(read_json(args.input), args.phase, args.evidence_kind)
            target = Path(args.output)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in rows), encoding="utf-8")
            print(f"Imported {len(rows)} rows; {sum(row['cost_usd'] is None for row in rows)} unknown deployment costs; "
                  f"{sum(row['evaluation_cache_hit'] for row in rows)} cached responses. Verify full-method cost and coverage.")
            return 0
        rows = []
        for line_number, line in enumerate(Path(args.input).read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"JSONL line {line_number}: {exc.msg}") from None
        result = summarize(rows, args.phase, min_cases=args.min_cases, min_success=args.min_success,
                           max_error=args.max_error, max_p95_ms=args.max_p95_ms,
                           quality_gate=args.quality_gate, monthly_tasks=args.monthly_tasks,
                           expected_coverage=read_json(args.expected_coverage) if args.expected_coverage else None)
        write_json(args.output, result)
        winner = result["cheapest_eligible_candidate"]
        if args.output:
            print(f"Phase {args.phase}: {len(result['candidates'])} candidates; "
                  f"cheapest eligible: {winner if winner else 'none (inspect gates and coverage)' }.")
        return 3 if args.require_winner and winner is None else 0
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
        print(f"benchmark_tools: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
