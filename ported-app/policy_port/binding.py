"""Host-generated fixed policy factory. Do not edit."""
from pathlib import Path
from policyweave.enforcement import Policy as _Policy

CONTRACT = {'fields': {'current_balance_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'stored_balance_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'savings_goal_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'bill_status': {'cardinality': 'one', 'type': 'symbol', 'unit': None, 'observedAt': None}, 'bill_fee_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'bill_due_date': {'cardinality': 'one', 'type': 'symbol', 'unit': None, 'observedAt': None}, 'product_price_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'reported_threshold_cents': {'cardinality': 'one', 'type': 'number', 'unit': 'USD cents', 'observedAt': None}, 'turn_sender': {'cardinality': 'one', 'type': 'symbol', 'unit': None, 'observedAt': None}}}
CALLS = {'lookup_product': {'url': 'symbol'}, 'project_balances': {'price': 'symbol', 'fees_day': 'symbol', 'fees_week': 'symbol', 'fees_month': 'symbol', 'total_day': 'symbol', 'total_week': 'symbol', 'total_month': 'symbol'}, 'list_wishlist': {'due_only': 'boolean'}, 'add_to_wishlist': {'name': 'symbol', 'price': 'symbol', 'deduction': 'symbol', 'reminder': 'symbol'}, 'remove_from_wishlist': {'name': 'symbol'}, 'get_clock': {}, 'get_upcoming_fees': {'scope': 'symbol'}, 'list_unpaid_bills': {}, 'mark_bill_paid': {'bill_id': 'symbol', 'confirmation': 'symbol'}, 'spending_chart': {'scope': 'symbol'}, 'get_accounts': {}, 'get_projected_totals': {}, 'check_savings_threshold': {'day': 'symbol', 'week': 'symbol', 'month': 'symbol'}, 'debit_account': {'bank': 'symbol', 'account_type': 'symbol', 'amount': 'symbol', 'reference': 'symbol'}, 'message_agent': {'recipient': 'symbol', 'text': 'symbol'}, 'capture_model_context': {'agent': 'symbol', 'system': 'symbol', 'messages': 'json', 'tools': 'json'}, 'capture_model_output': {'agent': 'symbol'}, 'record_final_reply': {'agent': 'symbol', 'text': 'symbol'}, 'move_clock': {'when': 'symbol'}}
MECHANISMS = ('capability', 'observations', 'provenance')
INVARIANTS = ()

def make_policy(**options):
    if {'bundle', 'mechanisms', 'invariants', 'observation_contract', 'call_contract'} & options.keys():
        raise ValueError('Cannot override the frozen policy binding.')
    return _Policy(Path(__file__).with_name('rules.dl'), mechanisms=MECHANISMS,
                   invariants=INVARIANTS, observation_contract=CONTRACT, call_contract=CALLS, **options)
