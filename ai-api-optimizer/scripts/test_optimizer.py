#!/usr/bin/env python3
"""Offline regression tests for accounting and evidence integrity; no model calls."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal, localcontext
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import benchmark_tools as bt
import budget_guard as bg
import openrouter_catalog as oc

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent


def observations(candidate="method-a", count=80, repeats=1, price=0.01):
    # Fabricated rows test selection arithmetic only; they are not real model evidence.
    return [dict(candidate_id=candidate, case_id=f"case-{i:03d}", repeat=r,
                 phase="holdout", success=True, error=False, critical_failure=False,
                 latency_ms=800, cost_usd=price, evaluation_cost_usd=0.001,
                 evaluation_cache_hit=False, cost_source="test-arithmetic-only",
                 evidence_kind="live") for i in range(count) for r in range(repeats)]


def export_rows(rows):
    failures = sum(not r["success"] and r["failureReason"] != 2 for r in rows)
    return {"version": 1, "results": {"version": 3, "results": rows, "stats": {
        "successes": sum(r["success"] for r in rows), "failures": failures,
        "errors": sum(r["failureReason"] == 2 for r in rows),
        "cacheHits": sum(r.get("response", {}).get("cached", False) for r in rows)}}}


def raw_row():
    return {"provider": {"id": "fake/provider", "label": "method-a"},
            "promptId": "prompt-hash", "testIdx": 0,
            "testCase": {"metadata": {"case_id": "case-001", "slices": ["edge"]},
                         "vars": {"input": "sample"}},
            "success": True, "failureReason": 0, "latencyMs": 99,
            "response": {"output": "ok", "cost": 0.02, "cached": False,
                         "metadata": {"evaluation_cost_usd": 0.003, "ttft_ms": 30}}}


class CostPlanTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((SKILL / "assets/eval-plan.example.json").read_text())

    def test_examples_count_every_stage_retry_and_grader(self):
        plan = bt.build_plan(self.plan)
        # 182 tasks per candidate; bounds .002 + .018 each.
        self.assertAlmostEqual(plan["total_bound_usd"], 3.64)
        self.assertAlmostEqual(plan["total_with_reserve_usd"], 4.14)
        self.assertTrue(plan["within_budget"])
        self.assertEqual(plan["candidates"]["example-cascade"]["max_calls_per_task"], 4)

    def test_over_budget_does_not_run(self):
        self.plan["budget_usd"] = 1
        self.assertFalse(bt.build_plan(self.plan)["within_budget"])

    def test_missing_prices_and_wrong_currency_are_not_assumed(self):
        self.plan["candidates"][0]["calls"][0]["input_usd_per_million"] = None
        with self.assertRaises(ValueError):
            bt.build_plan(self.plan)
        self.plan["currency"] = "EUR"
        with self.assertRaises(ValueError):
            bt.build_plan(self.plan)

    def test_invalid_money_and_calls(self):
        for value in (True, -1, float("nan"), float("inf")):
            plan = deepcopy(self.plan)
            plan["budget_usd"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                bt.build_plan(plan)
        self.plan["stages"][0]["repeats"] = 0
        with self.assertRaises(ValueError):
            bt.build_plan(self.plan)

    def test_zero_budget_never_accepts_positive_cost(self):
        self.plan.update(budget_usd=0, reserve_usd=0)
        for candidate in self.plan["candidates"]:
            candidate["calls"] = [{"name": "tiny", "role": "inference", "count": 1,
                                   "max_attempts": 1, "bound_usd_per_attempt": 1e-20}]
        self.assertFalse(bt.build_plan(self.plan)["within_budget"])


class SelectionTests(unittest.TestCase):
    def test_cheapest_qualifying_candidate_and_monthly_denominator(self):
        rows = observations("a", price=0.02) + observations("b", price=0.01)
        result = bt.summarize(rows, "holdout", monthly_tasks=10000, max_p95_ms=1000)
        self.assertEqual(result["cheapest_eligible_candidate"], "b")
        self.assertEqual(result["pareto_frontier"], ["b"])
        self.assertAlmostEqual(result["candidates"][1]["monthly_cost_for_attempted_tasks_usd"], 100)

    def test_cheaper_failed_quality_does_not_win(self):
        cheap = observations("cheap", price=0.001)
        for row in cheap[:15]:
            row["success"] = False
        result = bt.summarize(cheap + observations("passing"), "holdout")
        self.assertEqual(result["cheapest_eligible_candidate"], "passing")
        item = result["candidates"][0]
        self.assertAlmostEqual(item["cost_per_success_usd"], 0.08 / 65)

    def test_repeats_are_not_independent_and_wilson_is_conservative(self):
        for rows in (observations(count=30), observations(count=1, repeats=100)):
            result = bt.summarize(rows, "holdout")
            self.assertIsNone(result["cheapest_eligible_candidate"])
        self.assertAlmostEqual(bt.wilson(30, 30)["lower"], 0.8864866068, places=8)

    def test_unknown_cost_cache_synthetic_and_latency_block(self):
        changes = [dict(cost_usd=None), dict(evaluation_cache_hit=True),
                   dict(evidence_kind="synthetic"), dict(evidence_kind="unknown"),
                   dict(latency_ms=None), dict(latency_ms=9999)]
        for change in changes:
            rows = observations()
            # One extreme latency need not change p95; apply all rows consistently.
            for row in rows:
                row.update(change)
            with self.subTest(change=change):
                self.assertIsNone(bt.summarize(rows, "holdout", max_p95_ms=1000)["cheapest_eligible_candidate"])

    def test_critical_failure_blocks_even_high_average(self):
        rows = observations(count=1000)
        rows[0].update(success=False, critical_failure=True)
        self.assertIsNone(bt.summarize(rows, "holdout")["cheapest_eligible_candidate"])

    def test_expected_coverage_detects_absent_cases_and_candidates(self):
        rows = observations(count=80)
        manifest = {"candidate_ids": ["method-a"],
                    "cases": [{"case_id": f"case-{i:03d}", "repeat": 0} for i in range(81)]}
        result = bt.summarize(rows, "holdout", expected_coverage=manifest)
        self.assertIsNone(result["cheapest_eligible_candidate"])
        self.assertEqual(result["candidates"][0]["missing_case_repeat_pairs"], 1)
        manifest["cases"].pop()
        manifest["candidate_ids"].append("absent")
        result = bt.summarize(rows, "holdout", expected_coverage=manifest)
        self.assertIsNone(result["cheapest_eligible_candidate"])
        self.assertEqual(result["missing_expected_candidates"], ["absent"])

    def test_duplicate_invalid_numbers_and_conflicting_flags_rejected(self):
        rows = observations()
        with self.assertRaises(ValueError):
            bt.summarize(rows + [dict(rows[0])], "holdout")
        for change in (dict(cost_usd=True), dict(cost_usd=float("nan")),
                       dict(success="yes"), dict(critical_failure=True)):
            bad = deepcopy(rows)
            bad[0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                bt.summarize(bad, "holdout")

    def test_missing_phase_rejected_and_gates_not_silently_relaxed(self):
        with self.assertRaises(ValueError):
            bt.summarize(observations(), "pilot")
        result = bt.summarize(observations(count=2), "holdout", min_cases=2,
                              quality_gate="observed-case", min_success=1)
        self.assertEqual(result["cheapest_eligible_candidate"], "method-a")
        self.assertTrue(result["candidates"][0]["warnings"])


class PromptfooImportTests(unittest.TestCase):
    def test_preserves_response_telemetry_and_does_not_modify_source(self):
        raw = raw_row()
        original = deepcopy(raw)
        row = bt.normalize_promptfoo(export_rows([raw]), "holdout", "live")[0]
        self.assertEqual(row["candidate_id"], "method-a::prompt-hash")
        self.assertEqual(row["evaluation_cost_usd"], 0.003)
        self.assertEqual(row["ttft_ms"], 30)
        self.assertEqual(row["slices"], ["edge"])
        self.assertEqual(raw, original)

    def test_assertion_error_message_is_quality_failure(self):
        raw = raw_row()
        raw.update(success=False, failureReason=1, error="Expected a different answer")
        row = bt.normalize_promptfoo(export_rows([raw]), "holdout", "live")[0]
        self.assertFalse(row["error"])
        raw["failureReason"] = 2
        self.assertTrue(bt.normalize_promptfoo(export_rows([raw]), "holdout", "live")[0]["error"])

    def test_unknown_prices_and_evidence_are_preserved(self):
        raw = raw_row()
        del raw["response"]["cost"]
        row = bt.normalize_promptfoo(export_rows([raw]), "holdout")[0]
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(row["evidence_kind"], "unknown")

    def test_synthetic_provenance_cannot_be_overridden_by_live_flag(self):
        for meta in ({"measurement_mode": "synthetic"}, {"synthetic": True}):
            raw = raw_row()
            raw["response"]["metadata"].update(meta)
            row = bt.normalize_promptfoo(export_rows([raw]), "holdout", "live")[0]
            self.assertEqual(row["evidence_kind"], "synthetic")

    def test_cache_stats_unknown_schema_and_accounting_conflicts_fail(self):
        data = export_rows([raw_row()])
        data["results"]["stats"]["cacheHits"] = 1
        with self.assertRaises(ValueError):
            bt.normalize_promptfoo(data, "holdout")
        data["results"]["version"] = 99
        with self.assertRaises(ValueError):
            bt.normalize_promptfoo(data, "holdout")
        raw = raw_row()
        raw["metadata"] = {"evaluation_cost_usd": 1}
        with self.assertRaises(ValueError):
            bt.normalize_promptfoo(export_rows([raw]), "holdout")


class CatalogTests(unittest.TestCase):
    def test_decimal_unknowns_and_units(self):
        self.assertEqual(oc.decimal_price("0.0000002", 1000000), "0.2")
        self.assertEqual(oc.decimal_price("0", 1000000), "0")
        for value in (None, -1, "NaN", "Infinity", True, "bad", "1e10000"):
            with self.subTest(value=value):
                self.assertIsNone(oc.decimal_price(value))
        card = oc.pricing_fields({"prompt": "0.000001", "image": "0.02"})
        self.assertEqual(card["other_pricing_raw"]["image"], "0.02")

    def test_fixture_has_no_network_and_requires_exact_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "catalog.json"
            source.write_text(json.dumps({"data": [
                {"id": "vendor/alpha", "pricing": {"prompt": "0.000001"},
                 "top_provider": {"max_completion_tokens": 5000}}]}))
            args = argparse.Namespace(input=source, model=["vendor/alpha"], endpoints=False, timeout=1)
            with patch.object(oc, "get_json", side_effect=AssertionError("Unexpected network")):
                snapshot = oc.build_snapshot(args)
                self.assertEqual(snapshot["source"]["kind"], "fixture")
                self.assertIsNone(snapshot["models"][0]["pricing_usd_per_million_tokens"]["completion"])
                self.assertEqual(snapshot["models"][0]["max_output_tokens_capacity"], 5000)
                args.model = ["alpha"]
                with self.assertRaises(oc.CatalogError):
                    oc.build_snapshot(args)
                args.model = ["vendor/alpha"]
                args.endpoints = True
                with self.assertRaises(oc.CatalogError):
                    oc.build_snapshot(args)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "budget.sqlite"

    def test_exact_rounding_and_invalid_money(self):
        with localcontext() as context:
            context.prec = 1
            self.assertEqual(bg.to_nanos("1.2345678901"), 1234567891)
        self.assertEqual(bg.to_nanos("0.00000000001"), 1)
        for value in (0.1, True, "NaN", "Infinity", "-1"):
            with self.subTest(value=value), self.assertRaises(bg.BudgetError):
                bg.to_nanos(value)

    def test_cap_immutable_and_old_dispatch_not_reused(self):
        ledger = bg.BudgetLedger.initialize(self.path, "1")
        ledger.reserve("once", "0.75")
        with self.assertRaises(bg.BudgetError):
            ledger.reserve("once", "0.01")
        with self.assertRaises(bg.BudgetError):
            bg.BudgetLedger.initialize(self.path, "2")
        with self.assertRaises(bg.BudgetDenied):
            ledger.reserve("over", "0.3")
        self.assertEqual(bg.BudgetLedger(self.path).status()["reserved_usd"], "0.75")

    def test_rounding_cannot_expand_authorized_cap(self):
        ledger = bg.BudgetLedger.initialize(self.path, "0.00000000001")
        self.assertEqual(ledger.status()["cap_usd"], "0")
        with self.assertRaises(bg.BudgetDenied):
            ledger.reserve("tiny", "0.00000000001")

    def test_unknown_charges_stay_reserved_and_settlement_releases(self):
        ledger = bg.BudgetLedger.initialize(self.path, "1")
        ledger.reserve("request", "1")
        with self.assertRaises(bg.BudgetDenied):
            ledger.reserve("another", "0.1")
        ledger.settle("request", "0.5")
        ledger.reserve("another", "0.5")
        self.assertEqual(ledger.status()["remaining_usd"], "0")

    def test_actual_overrun_is_persisted_before_blocking(self):
        ledger = bg.BudgetLedger.initialize(self.path, "1")
        ledger.reserve("request", "0.5")
        result = ledger.settle("request", "1.1")
        self.assertTrue(result["settlement_overrun"])
        self.assertEqual(bg.BudgetLedger(self.path).status()["settled_usd"], "1.1")
        with self.assertRaises(bg.BudgetDenied):
            ledger.reserve("next", "0")

    def test_missing_ledger_never_creates_authorization(self):
        with self.assertRaises(bg.BudgetError):
            bg.BudgetLedger(self.path).reserve("request", "0.1")
        self.assertFalse(self.path.exists())

    def test_concurrent_processes_do_not_over_reserve(self):
        bg.BudgetLedger.initialize(self.path, "5")
        def reserve(index):
            return subprocess.run([sys.executable, str(HERE / "budget_guard.py"),
                "reserve", str(self.path), "--id", f"worker-{index}", "--bound-usd", "1"],
                capture_output=True, timeout=40).returncode
        with ThreadPoolExecutor(max_workers=12) as pool:
            codes = list(pool.map(reserve, range(12)))
        self.assertEqual(codes.count(0), 5)
        self.assertEqual(codes.count(3), 7)
        self.assertEqual(bg.BudgetLedger(self.path).status()["committed_usd"], "5")


if __name__ == "__main__":
    unittest.main(verbosity=2)
