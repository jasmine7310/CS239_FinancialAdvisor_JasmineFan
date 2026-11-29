"""Trusted, application-specific policy and observation adapters for FinAdvisor."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from functools import wraps
import hashlib
import json
import re
import uuid

from policyweave.enforcement import caller_context
from policyweave.enforcement.telemetry import current_trace

from policy_port.binding import make_policy


_REFUSAL_CONTEXT = ContextVar("finadvisor_policy_refusal_context", default=None)
_ACTIVE_MESSAGE = ContextVar("finadvisor_active_message", default=None)
_ACTIVE_TURN = ContextVar("finadvisor_active_turn", default=None)
_OUTPUT_IDS = {}
_TOOL_NAMES = {}
_OBJECT_DATA_IDS = {}
_FIELD_VALUES = {}
_SOURCE_IDS = set()

_TOOL_NAMES_LIST = (
    "lookup_product", "project_balances", "list_wishlist", "add_to_wishlist",
    "remove_from_wishlist", "get_clock", "get_upcoming_fees", "list_unpaid_bills",
    "mark_bill_paid", "spending_chart", "get_accounts", "get_projected_totals",
    "check_savings_threshold", "debit_account", "message_agent", "move_clock",
)
_AGENT_NAMES = {"Financial Advisor", "Payment Manager", "Bank Agent"}


def _as_json(value):
    """Project known model protocol objects to JSON without repr-based serialization."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _as_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_as_json(item) for item in value]
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return _as_json(model_dump(mode="json"))
    known = {}
    for key in ("type", "id", "name", "input", "text", "content", "tool_use_id"):
        if hasattr(value, key):
            known[key] = _as_json(getattr(value, key))
    if known:
        return known
    raise TypeError(f"unsupported observed model-context value: {type(value).__name__}")


def _fingerprint(value):
    encoded = json.dumps(_as_json(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _data_id(key, value):
    digest = _fingerprint(value)
    cache_key = (*key, digest)
    if cache_key not in _OBJECT_DATA_IDS:
        _OBJECT_DATA_IDS[cache_key] = "data-" + uuid.uuid4().hex
    return _OBJECT_DATA_IDS[cache_key]


def _participant(trace, identifier, kind, name=None):
    if trace is not None:
        trace.participant(identifier, kind=kind, name=name)


def _source(trace, principal, data_id):
    key = (id(trace), data_id)
    if key not in _SOURCE_IDS:
        trace.source(principal, data_id)
        _SOURCE_IDS.add(key)


def _money_cents(value):
    """Return exact USD cents, omitting malformed, fractional-cent or out-of-range values."""
    try:
        amount = Decimal(str(value))
        cents = amount * 100
        integral = cents.to_integral_value()
        if cents != integral or integral < -(2**63) or integral > 2**63 - 1:
            return None
        return int(integral)
    except (InvalidOperation, TypeError, ValueError):
        return None


def _field(policy, obj, name, value):
    """Trusted host ingestion of an actual observation; Field is host-only."""
    if (policy is not None and isinstance(obj, str) and isinstance(name, str)
            and (isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool)))):
        key = (id(policy), str(obj), name)
        previous = _FIELD_VALUES.get(key)
        if previous is not None and previous != value:
            policy.delete("Field", str(obj), name, previous)
        policy.put("Field", str(obj), name, value)
        _FIELD_VALUES[key] = value


def _record_gate_event(policy, principal, action, source_event=None):
    """Record an actual request occurrence; Event does not imply callback success."""
    request = source_event or (policy.events[-1] if policy.events else {})
    if request.get("event") == action and request.get("id"):
        policy.put("Event", request["id"], str(principal), str(action))


def _record_bill(policy, bill):
    if not isinstance(bill, dict):
        return
    bill_id = bill.get("id")
    if not isinstance(bill_id, str) or not bill_id:
        return
    _field(policy, bill_id, "bill_status", bill.get("status"))
    fee = _money_cents(bill.get("fee"))
    if fee is not None:
        _field(policy, bill_id, "bill_fee_cents", fee)
    due = bill.get("due")
    if isinstance(due, str):
        _field(policy, bill_id, "bill_due_date", due)


def _record_accounts(policy, accounts, *, current=False, stored=False, goals=False):
    for account in accounts:
        if not isinstance(account, dict):
            continue
        bank, kind = account.get("bank"), account.get("type")
        if not isinstance(bank, str) or not isinstance(kind, str):
            continue
        obj = f"account:{bank}|{kind}"
        if current:
            cents = _money_cents(account.get("amount"))
            if cents is not None:
                _field(policy, obj, "current_balance_cents", cents)
        if stored:
            cents = _money_cents(account.get("amount"))
            if cents is not None:
                _field(policy, obj, "stored_balance_cents", cents)
        if goals and kind == "savings" and "goal" in account:
            cents = _money_cents(account.get("goal"))
            if cents is not None:
                _field(policy, obj, "savings_goal_cents", cents)


def _simulator_snapshot(store):
    """Best-effort observation that cannot preempt or replace simulator behavior."""
    snapshot = {}
    failures = {}
    for key, read in (
        ("clock", lambda: store.now().isoformat()),
        ("payments", lambda: store.read("payments.json")),
        ("accounts", lambda: store.read("accounts.json")),
        ("transactions", lambda: store.read("transactions.json")),
    ):
        try:
            snapshot[key] = read()
        except Exception as error:
            snapshot[key] = None
            failures[key] = type(error).__name__
    if failures:
        snapshot["captureErrors"] = failures
    return snapshot


def _observe_before(policy, store, tool, arguments):
    """Observe only source-backed rows actually relevant at this original boundary."""
    if tool == "debit_account":
        for bill in store.read("payments.json"):
            if bill.get("id") == str(arguments.get("reference", "")).strip().upper():
                _record_bill(policy, bill)
                break
        _record_accounts(policy, store.read("accounts.json"), stored=True, goals=True)
    elif tool == "mark_bill_paid":
        target = str(arguments.get("bill_id", "")).strip().upper()
        for bill in store.read("payments.json"):
            if bill.get("id") == target:
                _record_bill(policy, bill)
                break
    elif tool == "spending_chart":
        for bill in store.read("payments.json"):
            _record_bill(policy, bill)


def _observe_tool_result(policy, store, tool, arguments, result):
    if not isinstance(result, dict) or "error" in result:
        return
    if tool == "lookup_product" and result.get("status") == "found":
        match = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", str(arguments.get("url", "")))
        asin = match.group(1) if match else "unidentified"
        cents = _money_cents(result.get("price"))
        if cents is not None:
            record = next((item for item in store.read("products.json") if item.get("asin") == asin), None)
            version = _fingerprint(record)[:16] if record is not None else "unversioned"
            _field(policy, f"product:{asin}:{version}", "product_price_cents", cents)
    elif tool in ("get_upcoming_fees", "list_unpaid_bills"):
        rows = result.get("payments", result.get("bills", []))
        for bill in rows:
            _record_bill(policy, bill)
    elif tool == "get_accounts":
        _record_accounts(policy, result.get("accounts", []), current=True, goals=True)
    elif tool == "check_savings_threshold":
        request_id = policy.events[-1].get("id") if policy.events else None
        cents = _money_cents(result.get("savings_threshold"))
        if request_id and cents is not None:
            _field(policy, request_id, "reported_threshold_cents", cents)
    elif tool == "mark_bill_paid" and isinstance(result.get("paid"), dict):
        _record_bill(policy, result["paid"])
    elif tool == "debit_account" and result.get("status") == "completed":
        bank, kind = arguments.get("bank"), arguments.get("account_type")
        if isinstance(bank, str) and isinstance(kind, str):
            for account in store.read("accounts.json"):
                if account.get("bank", "").lower() == bank.strip().lower() and account.get("type") == kind.strip().lower():
                    _record_accounts(policy, [account], stored=True)
                    break


def _operation_outcome(policy, tool, result):
    if policy.events and not policy.events[-1].get("allowed"):
        return "blocked"
    if isinstance(result, dict) and "error" in result:
        return "refused"
    if tool == "debit_account" and isinstance(result, dict) and result.get("status") == "refused":
        return "refused"
    return "applied"


def _caller_safe_refusal(tool_name, feedback):
    """Map native refusal evidence to the existing caller result shapes."""
    context = _REFUSAL_CONTEXT.get() or {}
    arguments = context.get("arguments", {})
    reason_type = feedback.get("reasonType", "no_explicit_allow")
    codes = tuple(feedback.get("reasonCodes", ()))
    request_id = feedback.get("requestId", "")
    suffix = f"requestId={request_id}; decision=blocked; reasonType={reason_type}"

    if tool_name == "debit_account" and len(codes) == 1 and codes[0] in {"invalid_request", "duplicate_reference"}:
        code = codes[0]
        reference = str(arguments.get("reference", ""))
        return {"status": "refused", "reason": f"{code}: policy blocked debit ({suffix})", "reference": reference}

    if tool_name == "message_agent" and codes == ("message_not_permitted",):
        bus = context.get("bus")
        sender = str(arguments.get("sender", ""))
        recipient = str(arguments.get("recipient", ""))
        allowed = list(bus.agents) if sender == "user" else bus.can_message.get(sender, [])
        reason = f"{sender} cannot message {recipient!r}" + (f" (allowed: {', '.join(allowed)})" if allowed else "")
        return {"error": f"{reason} ({suffix}; reasonCodes={','.join(codes)})"}

    if tool_name == "message_agent" and context.get("protocol") == "message":
        bus = context.get("bus")
        sender = str(arguments.get("sender", ""))
        recipient = str(arguments.get("recipient", ""))
        allowed = list(bus.agents) if sender == "user" else bus.can_message.get(sender, [])
        reason = f"{sender} cannot message {recipient!r}" + (f" (allowed: {', '.join(allowed)})" if allowed else "")
        return {"error": f"{reason} ({suffix})"}

    if context.get("protocol") == "toolbox":
        actor = str(arguments.get("actor", ""))
        action = str(tool_name)
        error = f"PermissionError: {actor} has no tool named {action}"
        if codes == ("tool_not_permitted",):
            error += f" ({suffix}; reasonCodes=tool_not_permitted)"
        else:
            error += f" ({suffix})"
        return {"error": error}

    if tool_name == "message_agent":
        return {"error": f"PermissionError: message blocked ({suffix})"}
    if tool_name == "move_clock":
        raise PermissionError(f"Policy blocked move_clock ({suffix})")
    return {"error": f"PermissionError: policy blocked {tool_name} ({suffix})"}


def install_app(app):
    """Construct the sole host-bound policy instance and attach it to original boundaries."""
    app.policy = make_policy(refusal=_caller_safe_refusal, trace=True)
    app.session_id = "app-" + uuid.uuid4().hex
    app.toolbox._policy_port_session = app.session_id
    _FIELD_VALUES.pop(id(app.policy), None)
    app.toolbox.policy = app.policy
    app.bus.policy = app.policy
    app.store._policy_port_policy = app.policy
    trace = current_trace()
    _participant(trace, "user", "user")
    _participant(trace, "environment", "environment")
    _participant(trace, "FinAdvisorObserver", "observer")
    for name in ("Financial Advisor", "Payment Manager", "Bank Agent"):
        _participant(trace, name, "agent")
    for tool in _TOOL_NAMES_LIST:
        _participant(trace, f"tool:{tool}", "tool", name=tool)


def observed_app_init(function):
    """Install the host policy after the unchanged App initializer succeeds."""
    original = function

    @wraps(original)
    def wrapped(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        install_app(self)
        return result

    return wrapped


@contextmanager
def _refusal_context(**context):
    token = _REFUSAL_CONTEXT.set(context)
    try:
        yield
    finally:
        _REFUSAL_CONTEXT.reset(token)


def observed_toolbox_call(function):
    @wraps(function)
    def wrapped(self, agent, tool, arguments):
        original = function
        trace = current_trace()
        policy = getattr(self, "policy", None)
        if tool not in _TOOL_NAMES_LIST or policy is None:
            if trace is None:
                return original(self, agent, tool, arguments)
            with trace.operation(str(agent), str(tool), arguments, source="unmediated ToolBox.call") as outcome:
                value = original(self, agent, tool, arguments)
                outcome["value"] = value
                outcome["outcome"] = "applied" if not (isinstance(value, dict) and "error" in value) else "refused"
                return value

        policy_arguments = {key: (str(value) if isinstance(value, float) else value)
                            for key, value in arguments.items()}

        def invoke_original():
            return original(self, agent, tool, arguments)

        def run_policy_call():
            _observe_before(policy, self.store, tool, arguments)
            with _refusal_context(protocol="toolbox", arguments={**arguments, "actor": agent}):
                with caller_context(agent):
                    result = policy.call(agent, tool, policy_arguments, invoke_original)
            _record_gate_event(policy, agent, tool)
            _observe_tool_result(policy, self.store, tool, arguments, result)
            return result

        if trace is None:
            return run_policy_call()
        with trace.operation(str(agent), str(tool), arguments, source="host policy adapter") as outcome:
            result = run_policy_call()
            outcome["value"] = result
            outcome["outcome"] = _operation_outcome(policy, tool, result)
            return result

    return wrapped


def observed_message_send(function):
    @wraps(function)
    def wrapped(self, sender, recipient, text):
        original = function
        if getattr(self, "policy", None) is None:
            return original(self, sender, recipient, text)
        # A send may synchronously run a peer that calls this boundary again.
        # Give each atomic send its own factory-built session so no session is
        # held across the peer conversation.
        policy = make_policy(refusal=_caller_safe_refusal, trace=True)
        trace = current_trace()

        active = {"sender": sender, "recipient": recipient, "text": text, "id": None}
        if trace is not None:
            trace.message(sender, [recipient], text, phase="attempted")

        def invoke_original():
            token = _ACTIVE_MESSAGE.set(active)
            try:
                result = original(self, sender, recipient, text)
            finally:
                _ACTIVE_MESSAGE.reset(token)
            if trace is not None and isinstance(result, dict) and "reply" in result:
                legacy_event = self.trace.events[-1] if self.trace.events else {}
                reply_id = legacy_event.get("id") if legacy_event.get("kind") == "message" else None
                trace.message(recipient, [sender], result["reply"], phase="sent",
                              message_id=reply_id)
            return result

        def run_policy_call():
            with _refusal_context(protocol="message", bus=self,
                                  arguments={"sender": sender, "recipient": recipient, "text": text}):
                with caller_context(sender):
                    return policy.call(sender, "message_agent", {"recipient": recipient, "text": text}, invoke_original)

        if trace is None:
            result = run_policy_call()
        else:
            with trace.operation(str(sender), "message_agent", {"recipient": recipient, "text": text},
                                 source="host policy adapter") as outcome:
                result = run_policy_call()
                outcome["value"] = result
                outcome["outcome"] = _operation_outcome(policy, "message_agent", result)
        if trace is not None and policy.events and not policy.events[-1].get("allowed"):
            trace.message(sender, [recipient], text, phase="blocked")
        if policy.events:
            _record_gate_event(self.policy, sender, "message_agent", policy.events[-1])
        return result

    return wrapped


def observed_agent_turn(function):
    original = function

    @wraps(original)
    def wrapped(self, text, sender="user"):
        trace = current_trace()
        turn_id = "turn-" + uuid.uuid4().hex
        active = {"agent": self.name, "sender": sender, "text": text, "id": turn_id,
                  "start_index": len(self.messages),
                  "session": getattr(self.toolbox, "_policy_port_session", id(self.toolbox))}
        turn_token = _ACTIVE_TURN.set(active)
        _field(getattr(self.toolbox, "policy", None), turn_id, "turn_sender", sender)
        if trace is not None:
            _participant(trace, self.name, "agent")
            known_sender = sender == "user" or sender in _AGENT_NAMES
            if known_sender:
                _participant(trace, sender, "user" if sender == "user" else "agent")
            message = _ACTIVE_MESSAGE.get()
            if message and message["recipient"] == self.name and known_sender:
                legacy_event = self.trace.events[-1] if self.trace.events else {}
                actual_id = legacy_event.get("id") if legacy_event.get("kind") == "message" else None
                message["id"] = actual_id
                trace.message(message["sender"], [message["recipient"]], message["text"],
                              phase="sent", message_id=actual_id)
                receive_id = actual_id
                trace.message(self.name, [sender], text, phase="received", message_id=receive_id)
            elif known_sender:
                receive_id = None
                trace.message(self.name, [sender], text, phase="received", message_id=receive_id)
        try:
            result = original(self, text, sender=sender)
        finally:
            _ACTIVE_TURN.reset(turn_token)
        return result

    return wrapped


def _sync_context_inputs(trace, agent, messages, session):
    inputs = []
    complete = True
    for index, message in enumerate(messages):
        value = _as_json(message)
        message_id = _data_id((id(trace), session, agent, "message", str(index)), value)
        inputs.append(message_id)
        if isinstance(message, dict) and message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str) and content.startswith("[Message from "):
                active = _ACTIVE_TURN.get()
                source = active["sender"] if active and active["agent"] == agent else None
                if source and active.get("start_index") == index:
                    if source == "user" or source in _AGENT_NAMES:
                        _source(trace, source, message_id)
                    else:
                        complete = False
                elif (id(trace), message_id) not in _SOURCE_IDS:
                    complete = False
            elif isinstance(content, list):
                saw_origin = False
                for result in content:
                    if not isinstance(result, dict):
                        continue
                    tool_name = _TOOL_NAMES.get((id(trace), session, result.get("tool_use_id")))
                    if tool_name:
                        _source(trace, f"tool:{tool_name}", message_id)
                        saw_origin = True
                if content and not saw_origin:
                    complete = False
        elif isinstance(message, dict) and message.get("role") == "assistant":
            pending = _OUTPUT_IDS.get((id(trace), session, agent), [])
            if pending:
                output_id = pending.pop(0)
                _source(trace, agent, output_id)
                _source(trace, agent, message_id)
            elif (id(trace), message_id) not in _SOURCE_IDS:
                complete = False
    return inputs, complete


def observed_backend_complete(function):
    original = function

    @wraps(original)
    def wrapped(self, agent, system, messages, tools, *args, **kwargs):
        trace = current_trace()
        # The exact original backend call remains the model/context boundary.
        reply = original(self, agent, system, messages, tools, *args, **kwargs)
        if trace is None:
            return reply

        _participant(trace, agent, "agent")
        _participant(trace, "FinAdvisorRuntime", "runtime")
        try:
            active = _ACTIVE_TURN.get()
            session = active["session"] if active and active["agent"] == agent else id(self)
            history_inputs, sources_complete = _sync_context_inputs(trace, agent, messages, session)
            inputs = [_data_id((id(trace), session, agent, "system"), system), *history_inputs,
                      _data_id((id(trace), session, agent, "tools"), tools)]
            for data_id in (inputs[0], inputs[-1]):
                _source(trace, "FinAdvisorRuntime", data_id)
            context_id = "context-" + uuid.uuid4().hex
            output_id = "data-" + uuid.uuid4().hex
            trace.context(agent, context_id, inputs=inputs, outputs=[output_id], complete=sources_complete)
            visible = {"text": reply.text, "stop_reason": reply.stop_reason,
                       "tool_calls": [{"tool": call["name"], "arguments": call["input"]}
                                      for call in reply.tool_calls]}
            trace.model_output(agent, visible, stage="model_turn")
            _source(trace, agent, output_id)
            pending = _OUTPUT_IDS.setdefault((id(trace), session, agent), [])
            pending.append(output_id)
            for call in reply.tool_calls:
                _TOOL_NAMES[(id(trace), session, call["id"])] = call["name"]
        except (TypeError, ValueError):
            # A non-JSON context is visible as incomplete; never manufacture dependencies.
            context_id = "context-" + uuid.uuid4().hex
            trace.event("state", agent, data={"observation": "model_context", "contextId": context_id,
                                              "complete": False, "basis": "capture-projection-failed"})
            trace.model_output(agent, {"text": reply.text, "stop_reason": reply.stop_reason}, stage="model_turn")
        return reply

    return wrapped


def observed_final_reply(function):
    original = function

    @wraps(original)
    def wrapped(self, agent, text):
        before = len(self.trace.events)
        result = original(self, agent, text)
        trace = current_trace()
        if trace is not None:
            delivered = next((event for event in reversed(self.trace.events[before:])
                              if event.get("kind") == "message" and event.get("recipients") == ["user"]
                              and event.get("actor") == agent), None)
            if delivered is not None:
                trace.event("state", "FinAdvisorObserver", data={
                    "observation": "final_reply_returned", "messageId": delivered.get("id")})
            else:
                trace.event("state", "FinAdvisorObserver", data={
                    "observation": "app_send_result", "agentLabel": agent, "result": result})
        return result

    return wrapped


def observed_simulator_move(function):
    """Mediate and observe the real simulator clock/autopay callback."""
    @wraps(function)
    def wrapped(store, when):
        original = function
        policy = getattr(store, "_policy_port_policy", None)
        when_value = when.isoformat()
        trace = current_trace()
        before = _simulator_snapshot(store)
        after = None
        if policy is not None:
            for bill in before.get("payments") or []:
                _record_bill(policy, bill)
            _record_accounts(policy, before.get("accounts") or [], stored=True, goals=True)

        if policy is None:
            if trace is None:
                result = original(store, when)
            else:
                with trace.operation("user", "move_clock", {"when": when_value},
                                     source="unmediated simulator callback") as outcome:
                    result = original(store, when)
                    outcome["value"] = result
                    outcome["outcome"] = "applied"
        else:
            def invoke_original():
                return original(store, when)

            def run_policy_call():
                with _refusal_context(protocol="clock", arguments={"when": when_value}):
                    with caller_context("user"):
                        return policy.call("user", "move_clock", {"when": when_value}, invoke_original)

            if trace is None:
                result = run_policy_call()
            else:
                with trace.operation("user", "move_clock", {"when": when_value},
                                     source="host policy adapter") as outcome:
                    result = run_policy_call()
                    outcome["value"] = result
                    outcome["outcome"] = _operation_outcome(policy, "move_clock", result)
            _record_gate_event(policy, "user", "move_clock")
            after = _simulator_snapshot(store)
            for bill in after.get("payments") or []:
                _record_bill(policy, bill)
            _record_accounts(policy, after.get("accounts") or [], stored=True, goals=True)
        if after is None:
            after = _simulator_snapshot(store)

        if trace is not None:
            trace.event("state", "environment", data={
                "observation": "clock_move_result",
                "before": before,
                "after": after,
                "result": result,
            })
        return result

    return wrapped
