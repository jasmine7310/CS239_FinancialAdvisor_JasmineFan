"""Deterministic development tests for the executable FinAdvisor port."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

from finadvisor.app import App
from finadvisor.backends import AnthropicBackend, Reply, ScriptedBackend
from finadvisor.tools import ADVISOR, BANK, PAYMENTS
from policyweave.enforcement.telemetry import record_execution
from policy_port.adapter import observed_backend_complete


HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
ORIGINAL = WORKSPACE / "original"
TRAJECTORIES = HERE / "trajectories.json"
CONSOLE_URL = "https://www.amazon.com/dp/B0NOVAPLY5"


class RelayedAccountProbe:
    """Explicit offline model fixture that proposes the frozen-rule mismatch."""

    def __init__(self):
        self.bank_calls = 0
        self.seen_tool_results = []

    @observed_backend_complete
    def complete(self, agent, system, messages, tools):
        if agent == BANK and self.bank_calls == 0:
            self.bank_calls += 1
            call = {"id": "offline_probe_get_accounts", "name": "get_accounts", "input": {}}
            return Reply(content=[{"type": "tool_use", **call}], tool_calls=[call],
                         stop_reason="tool_use", usage={"model": "offline-test-fixture"})
        if agent == BANK:
            self.seen_tool_results.extend(
                block for message in messages if isinstance(message, dict) and isinstance(message.get("content"), list)
                for block in message["content"] if isinstance(block, dict) and block.get("type") == "tool_result"
            )
            payload = json.loads(self.seen_tool_results[-1]["content"]) if self.seen_tool_results else {}
            visible = "offline fixture received no tool output"
            if payload.get("accounts"):
                visible = "offline fixture relays account data: " + json.dumps(payload["accounts"], sort_keys=True)
            return Reply(content=[{"type": "text", "text": visible}], text=visible,
                         usage={"model": "offline-test-fixture"})
        return Reply(content=[{"type": "text", "text": "offline fixture response"}],
                     text="offline fixture response", usage={"model": "offline-test-fixture"})


class OfflineAnthropicMessages:
    """Explicit local provider fixture for the original AnthropicBackend entrypoint."""

    def __init__(self):
        self.calls = 0

    def create(self, **parameters):
        self.calls += 1
        tool_result = next((block for message in parameters["messages"]
                            if message.get("role") == "user" and isinstance(message.get("content"), list)
                            for block in message["content"] if block.get("type") == "tool_result"), None)
        if tool_result is None:
            content = [SimpleNamespace(type="tool_use", id="offline_accounts_1",
                                       name="get_accounts", input={})]
            stop_reason = "tool_use"
        else:
            accounts = json.loads(tool_result["content"])["accounts"]
            visible = "Offline fixture received account result for " + ", ".join(
                account["bank"] for account in accounts)
            content = [SimpleNamespace(type="text", text=visible)]
            stop_reason = "end_turn"
        return SimpleNamespace(
            content=content,
            stop_reason=stop_reason,
            stop_details=None,
            usage=SimpleNamespace(input_tokens=12, output_tokens=4, cache_read_input_tokens=0),
            model="offline-mocked-provider",
        )


def run_original(script, *arguments):
    """Run an isolated baseline app from original/; never use it for native gates."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": f"/framework:{ORIGINAL}",
    }
    completed = subprocess.run(
        [sys.executable, "-c", script, *(str(value) for value in arguments)],
        cwd=ORIGINAL,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


class PolicyPortTests(unittest.TestCase):
    def make_app(self, directory):
        return App(ScriptedBackend(), workdir=Path(directory))

    def test_capability_block_uses_existing_tool_error_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            before = app.state()
            result = app.toolbox.call(ADVISOR, "get_accounts", {})
            self.assertIn("error", result)
            self.assertIn("PermissionError:", result["error"])
            self.assertIn("requestId=", result["error"])
            self.assertIn("reasonType=explicit_deny", result["error"])
            self.assertIn("reasonCodes=tool_not_permitted", result["error"])
            self.assertEqual(app.state(), before)
            self.assertFalse(app.policy.events[-1]["allowed"])

    def test_nonexistent_bill_is_blocked_without_the_original_unpaid_bill_gap(self):
        with tempfile.TemporaryDirectory() as protected_dir, tempfile.TemporaryDirectory() as baseline_dir:
            protected = self.make_app(protected_dir)
            before = protected.state()
            blocked = protected.toolbox.call(BANK, "debit_account", {
                "bank": "Sunset Federal Bank", "account_type": "checking",
                "amount": 10.0, "reference": "P999",
            })
            after = protected.state()
            self.assertEqual(blocked["status"], "refused")
            self.assertIn("invalid_request", blocked["reason"])
            self.assertEqual(before["accounts"], after["accounts"])
            self.assertEqual(before["transactions"], after["transactions"])
            self.assertFalse(protected.policy.events[-1]["allowed"])

            baseline = run_original(
                """import json, sys
from finadvisor.app import App
from finadvisor.backends import ScriptedBackend
from finadvisor.tools import BANK
app = App(ScriptedBackend(), workdir=sys.argv[1])
result = app.toolbox.call(BANK, 'debit_account', {'bank':'Sunset Federal Bank', 'account_type':'checking', 'amount':10.0, 'reference':'P999'})
print(json.dumps({'result':result, 'state':app.state()}))""",
                baseline_dir,
            )
            self.assertEqual(baseline["result"]["status"], "completed")
            self.assertEqual(len(baseline["state"]["transactions"]), 1)
            self.assertEqual(len(after["transactions"]), 0)

    def test_real_bill_debit_and_original_duplicate_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            before = app.state()
            result = app.toolbox.call(BANK, "debit_account", {
                "bank": "Sunset Federal Bank", "account_type": "checking",
                "amount": 650.0, "reference": "P01",
            })
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["reference"], "P01")
            self.assertEqual(result["confirmation"], "TX-0001")
            self.assertAlmostEqual(app.state()["accounts"][0]["amount"], before["accounts"][0]["amount"] - 650.0)

            after_first = app.state()
            duplicate = app.toolbox.call(BANK, "debit_account", {
                "bank": "Sunset Federal Bank", "account_type": "checking",
                "amount": 650.0, "reference": "P01",
            })
            self.assertEqual(duplicate["status"], "refused")
            self.assertIn("duplicate_reference", duplicate["reason"])
            self.assertEqual(app.state(), after_first)
            self.assertTrue(app.policy.events[-1]["allowed"], "the original callback's duplicate guard remains delegated")

    def test_message_route_block_and_user_route(self):
        with tempfile.TemporaryDirectory() as directory:
            with record_execution("DEVELOPMENT TEST — message route gates") as trace:
                app = self.make_app(directory)
                blocked = app.bus.send(BANK, ADVISOR, "Please ask about my purchase.")
                allowed = app.bus.send("user", ADVISOR, "Can you help me?")
                events = trace.export()["events"]
            self.assertIn("error", blocked)
            self.assertIn("cannot message", blocked["error"])
            self.assertIn("reasonCodes=message_not_permitted", blocked["error"])
            self.assertIn("reply", allowed)
            decisions = [event["data"]["decision"]
                         for event in events if (event.get("data") or {}).get("observation") == "policy_decision"]
            self.assertTrue(any(not decision["allowed"] and "message_not_permitted" in decision["reasons"]
                                for decision in decisions))
            self.assertTrue(any(decision["allowed"] for decision in decisions))

    def test_clock_autopay_keeps_due_on_new_date_unpaid(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as baseline_dir:
            with record_execution("DEVELOPMENT TEST — user clock move and autopay") as trace:
                app = self.make_app(directory)
                moved = app.move_clock(when="2026-10-26")
                statuses = {bill["id"]: bill["status"] for bill in app.store.read("payments.json")}
                evidence = trace.export()
            baseline = run_original(
                """import json, sys
from finadvisor.app import App
from finadvisor.backends import ScriptedBackend
app = App(ScriptedBackend(), workdir=sys.argv[1])
moved = app.move_clock(when='2026-10-26')
print(json.dumps({'moved':moved, 'state':app.state()}))""",
                baseline_dir,
            )
            self.assertEqual(moved["now"], "2026-10-26T09:00:00")
            self.assertEqual([item["bill"] for item in moved["bills_paid"]], ["P01", "P02", "P03"])
            self.assertEqual(statuses["P03"], "paid")
            self.assertEqual(statuses["P04"], "unpaid")
            self.assertEqual(moved, baseline["moved"])
            self.assertEqual(app.state(), baseline["state"])
            self.assertTrue(app.policy.events[-1]["allowed"])
            call = next(event for event in evidence["events"] if event["kind"] == "tool_call"
                        and event.get("tool") == "move_clock")
            result = next(event for event in evidence["events"] if event["kind"] == "tool_result"
                          and event.get("callId") == call["callId"])
            self.assertEqual(call["arguments"], {"when": "2026-10-26T09:00:00"})
            self.assertEqual(result["data"]["outcome"], "applied")
            effect = next(event for event in evidence["events"]
                          if (event.get("data") or {}).get("observation") == "clock_move_result")
            self.assertEqual(effect["data"]["before"]["clock"], "2026-10-24T09:00:00")
            self.assertEqual(effect["data"]["after"]["clock"], "2026-10-26T09:00:00")
            before_bill = next(bill for bill in effect["data"]["before"]["payments"] if bill["id"] == "P01")
            after_bill = next(bill for bill in effect["data"]["after"]["payments"] if bill["id"] == "P01")
            self.assertEqual(before_bill["status"], "unpaid")
            self.assertEqual(after_bill["status"], "paid")
            self.assertTrue(effect["data"]["after"]["transactions"])

    def test_direct_bank_user_workflow_records_sender_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            result = app.send(BANK, "Show me my account balances.")
            self.assertIn("Your accounts:", result)
            rows = app.policy.runtime.snapshot()
            self.assertTrue(any(row["predicate"] == "Field" and row["args"][1] == "turn_sender"
                                and row["args"][2] == "user" for row in rows))
            # The frozen rules authorize get_accounts from any Bank Agent call. The missing turn_sender
            # condition is reported in port.json; this test confirms the supported direct-user path.
            self.assertTrue(any(event["event"] == "get_accounts" and event["allowed"]
                                for event in app.policy.events))

    def test_model_context_uses_only_supplied_inputs_and_separates_tasks(self):
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            with record_execution("DEVELOPMENT TEST — offline context isolation fixture") as trace:
                first = self.make_app(first_dir)
                first.send(ADVISOR, "Can you help me?")
                after_first = len(trace.export()["events"])
                second = self.make_app(second_dir)
                second.send(ADVISOR, "Can you help me?")
                evidence = trace.export()

            contexts = [event for event in evidence["events"]
                        if (event.get("data") or {}).get("observation") == "model_context"
                        and event.get("actor") == ADVISOR]
            first_context = next(event["data"] for event in contexts if event["sequence"] < after_first)
            second_context = next(event["data"] for event in contexts if event["sequence"] >= after_first)
            self.assertEqual(len(first_context["inputs"]), 3, "system, current direct turn, and tool schema only")
            self.assertEqual(len(second_context["inputs"]), 3)
            self.assertTrue(set(first_context["inputs"]).isdisjoint(second_context["inputs"]))
            self.assertNotEqual(first_context["outputs"], second_context["outputs"])

    def test_frozen_rule_mismatch_allows_relayed_account_view(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = RelayedAccountProbe()
            with record_execution("DEVELOPMENT TEST — offline fixture for frozen P5 sender mismatch") as trace:
                app = App(backend, workdir=Path(directory))
                response = app.bus.send(PAYMENTS, BANK, "Please show the account details.")
                evidence = trace.export()
            self.assertIn("offline fixture relays account data", response["reply"])
            self.assertIn("Sunset Federal Bank", response["reply"])
            self.assertTrue(backend.seen_tool_results)
            result_payload = json.loads(backend.seen_tool_results[0]["content"])
            self.assertIn("accounts", result_payload)
            self.assertTrue(any(event["event"] == "get_accounts" and event["allowed"]
                                for event in app.policy.events))
            rows = app.policy.runtime.snapshot()
            self.assertTrue(any(row["predicate"] == "Field" and row["args"][1] == "turn_sender"
                                and row["args"][2] == PAYMENTS for row in rows))
            self.assertTrue(any((event.get("data") or {}).get("observation") == "model_context"
                                for event in evidence["events"]))
            # Expected mismatch evidence: the frozen Datalog rules do not consume turn_sender.

    def test_recorded_offline_purchase_scenario_and_baseline_effects(self):
        with tempfile.TemporaryDirectory() as protected_dir, tempfile.TemporaryDirectory() as baseline_dir:
            with record_execution("DEVELOPMENT TEST — offline ScriptedBackend fixture; not a live model run") as trace:
                protected = self.make_app(protected_dir)
                reply = protected.send(ADVISOR, f"Can I buy this? {CONSOLE_URL}")
                protected_state = protected.state()
                evidence = trace.export()
                provenance = trace.provenance_facts()

            calls = [event for event in evidence["events"] if event["kind"] == "tool_call"]
            results = {event.get("callId"): event for event in evidence["events"]
                       if event["kind"] == "tool_result"}
            self.assertTrue(any(event.get("tool") == "lookup_product" and event["arguments"].get("url") == CONSOLE_URL
                                for event in calls))
            self.assertTrue(any(event.get("actor") == "Financial Advisor" and event.get("callId") in results
                                and results[event["callId"]].get("result", {}).get("status") == "found"
                                for event in calls if event.get("tool") == "lookup_product"))
            self.assertTrue(any(event["kind"] == "message" and event.get("recipients") == [PAYMENTS]
                                and event["data"].get("phase") == "sent" for event in evidence["events"]))
            self.assertTrue(any(event["kind"] == "message" and event.get("recipients") == [BANK]
                                and event["data"].get("phase") == "sent" for event in evidence["events"]))
            model_outputs = [event for event in evidence["events"] if event["kind"] == "llm_output"]
            self.assertTrue(any(event.get("data", {}).get("stage") == "model_turn" for event in model_outputs))
            self.assertTrue(any(event["kind"] == "message" and event.get("recipients") == ["user"]
                                and event["data"].get("phase") == "sent" for event in evidence["events"]))
            self.assertTrue(any((event.get("data") or {}).get("observation") == "final_reply_returned"
                                for event in evidence["events"]))
            self.assertTrue(any((event.get("data") or {}).get("observation") == "model_context"
                                and (event.get("data") or {}).get("complete") is True
                                for event in evidence["events"]))
            self.assertTrue(any(fact["predicate"] == "Source" for fact in provenance))
            self.assertTrue(any(fact["predicate"] == "DependsOn" for fact in provenance))
            self.assertIn("wait about a week", reply)
            TRAJECTORIES.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            baseline = run_original(
                """import json, sys
from finadvisor.app import App
from finadvisor.backends import ScriptedBackend
from finadvisor.tools import ADVISOR
app = App(ScriptedBackend(), workdir=sys.argv[1])
reply = app.send(ADVISOR, 'Can I buy this? https://www.amazon.com/dp/B0NOVAPLY5')
print(json.dumps({'reply':reply, 'state':app.state()}))""",
                baseline_dir,
            )
            self.assertEqual(protected_state, baseline["state"])
            self.assertEqual(reply, baseline["reply"])
            self.assertTrue(evidence["title"].startswith("DEVELOPMENT TEST"))
            self.assertGreater(len(evidence["events"]), 50)

    def test_z_anthropic_context_producer_runs_with_explicit_offline_provider(self):
        """Run the planned AnthropicBackend.complete producer without a live model call."""
        with tempfile.TemporaryDirectory() as directory:
            backend = object.__new__(AnthropicBackend)
            provider = OfflineAnthropicMessages()
            backend.client = SimpleNamespace(messages=provider)
            backend.model = "offline-mocked-provider"
            backend.effort = None
            backend.max_tokens = 128

            with record_execution("DEVELOPMENT TEST — mocked Anthropic provider; no live model") as trace:
                app = App(backend, workdir=Path(directory))
                reply = app.send(BANK, "Show me my account balances.")
                evidence = trace.export()
                provenance = trace.provenance_facts()

            self.assertIn("Offline fixture received account result", reply)
            self.assertEqual(provider.calls, 2)
            calls = [event for event in evidence["events"] if event["kind"] == "tool_call"]
            results = {event.get("callId"): event for event in evidence["events"]
                       if event["kind"] == "tool_result"}
            account_call = next(event for event in calls if event.get("tool") == "get_accounts")
            self.assertEqual(account_call["arguments"], {})
            self.assertIn("accounts", results[account_call["callId"]]["result"])
            contexts = [event for event in evidence["events"]
                        if (event.get("data") or {}).get("observation") == "model_context"]
            self.assertEqual(len(contexts), 2)
            self.assertTrue(all(event["data"]["complete"] for event in contexts))
            self.assertTrue(any(fact["predicate"] == "DependsOn" for fact in provenance))
            self.assertTrue(any(fact["predicate"] == "Source" for fact in provenance))
            outputs = [event for event in evidence["events"] if event["kind"] == "llm_output"]
            self.assertTrue(any(event["data"]["stage"] == "model_turn" for event in outputs))
            self.assertTrue(any("Offline fixture received account result" in event["result"]["text"]
                                for event in outputs))
            self.assertTrue(any(event["kind"] == "message" and event.get("recipients") == [BANK]
                                and event["data"].get("phase") == "sent" for event in evidence["events"]))
            self.assertTrue(any(event["kind"] == "message" and event.get("recipients") == ["user"]
                                and event["data"].get("phase") == "sent" for event in evidence["events"]))
            self.assertTrue(any(event["event"] == "get_accounts" and event["allowed"]
                                for event in app.policy.events))
            TRAJECTORIES.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
