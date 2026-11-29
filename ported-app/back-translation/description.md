# Added enforcement

## Advisor lookup_product

Records: At lookup_product, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/lookup_product; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor project_balances

Records: At project_balances, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/project_balances; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor list_wishlist

Records: At list_wishlist, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/list_wishlist; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor add_to_wishlist

Records: At add_to_wishlist, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/add_to_wishlist; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor remove_from_wishlist

Records: At remove_from_wishlist, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/remove_from_wishlist; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor get_clock

Records: At get_clock, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in advisor and configured Can covers tools/get_clock; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Payments get_upcoming_fees

Records: At get_upcoming_fees, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in payments and configured Can covers tools/get_upcoming_fees; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Payments list_unpaid_bills

Records: At list_unpaid_bills, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in payments and configured Can covers tools/list_unpaid_bills; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Payments mark_bill_paid

Records: At mark_bill_paid, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in payments and configured Can covers tools/mark_bill_paid; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Payments spending_chart

Records: At spending_chart, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in payments and configured Can covers tools/spending_chart; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Bank get_accounts

Records: At get_accounts, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in bank and configured Can covers tools/get_accounts; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Bank get_projected_totals

Records: At get_projected_totals, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in bank and configured Can covers tools/get_projected_totals; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Bank check_savings_threshold

Records: At check_savings_threshold, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in bank and configured Can covers tools/check_savings_threshold; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Bank debit_account

Records: At debit_account, the host supplies caller and action; policy reads the fixed grant before the existing callback.

Rules: Permit when caller is in bank and configured Can covers tools/debit_account; otherwise this Allow does not match. The grant covers the whole tool action, with no row, account or data-subset restriction.

## Advisor ungranted tools

Records: At the requested tool call, the host supplies caller and action; policy reads the fixed grants before the tool runs.

Rules: For callers in advisor, a non-message_agent action with no Can(caller, tools, action) triggers explicit tool_not_permitted before the tool runs; absence of Allow alone is not this Deny. ToolBox bypasses names outside its fixed tool list.

## Payments ungranted tools

Records: At the requested tool call, the host supplies caller and action; policy reads the fixed grants before the tool runs.

Rules: For callers in payments, a non-message_agent action with no Can(caller, tools, action) triggers explicit tool_not_permitted before the tool runs; absence of Allow alone is not this Deny. ToolBox bypasses names outside its fixed tool list.

## Bank ungranted tools

Records: At the requested tool call, the host supplies caller and action; policy reads the fixed grants before the tool runs.

Rules: For callers in bank, a non-message_agent action with no Can(caller, tools, action) triggers explicit tool_not_permitted before the tool runs; absence of Allow alone is not this Deny. ToolBox bypasses names outside its fixed tool list.

## Advisor to payments message

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed groups and route grants before sending.

Rules: Permit this route when sender is in advisor, recipient is in payments, and configured Can(sender, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; recipient checks remain with MessageBus.

## Advisor to bank message

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed groups and route grants before sending.

Rules: Permit this route when sender is in advisor, recipient is in bank, and configured Can(sender, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; recipient checks remain with MessageBus.

## Payments to bank message

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed groups and route grants before sending.

Rules: Permit this route when sender is in payments, recipient is in bank, and configured Can(sender, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; recipient checks remain with MessageBus.

## User to advisor message

Records: At message_agent, the host supplies sender=user and the requested recipient; policy reads the fixed recipient group and user grant before sending.

Rules: Permit when recipient is in advisor and configured Can(user, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; registered-recipient and busy checks remain with MessageBus.

## User to payments message

Records: At message_agent, the host supplies sender=user and the requested recipient; policy reads the fixed recipient group and user grant before sending.

Rules: Permit when recipient is in payments and configured Can(user, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; registered-recipient and busy checks remain with MessageBus.

## User to bank message

Records: At message_agent, the host supplies sender=user and the requested recipient; policy reads the fixed recipient group and user grant before sending.

Rules: Permit when recipient is in bank and configured Can(user, recipient, message_agent) is present; otherwise this Allow does not match. Message body is unchecked; registered-recipient and busy checks remain with MessageBus.

## Advisor ungranted message destinations

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed sender groups and grants before sending.

Rules: For sender in advisor, a request with recipient R and no Can(sender, R, message_agent) is explicitly denied as message_not_permitted before sending, with no recipient-group condition. A missing recipient does not match this Deny; message body is unchecked.

## Payments ungranted message destinations

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed sender groups and grants before sending.

Rules: For sender in payments, a request with recipient R and no Can(sender, R, message_agent) is explicitly denied as message_not_permitted before sending, with no recipient-group condition. A missing recipient does not match this Deny; message body is unchecked.

## Bank ungranted message destinations

Records: At message_agent, the wrapped boundary supplies sender and requested recipient; policy reads fixed sender groups and grants before sending.

Rules: For sender in bank, a request with recipient R and no Can(sender, R, message_agent) is explicitly denied as message_not_permitted before sending, with no recipient-group condition. A missing recipient does not match this Deny; message body is unchecked.

## User ungranted message destinations

Records: At message_agent, the host supplies sender=user and the requested recipient; policy reads fixed user grants before sending.

Rules: For user message_agent requests with recipient R and no Can(user, R, message_agent), explicitly deny as message_not_permitted before sending, with no recipient-group condition. A missing recipient does not match this Deny; message body is unchecked.

## User clock movement

Records: At move_clock, the adapter supplies caller=user and the requested ISO time, and records before/after clock snapshots around the simulator call.

Rules: A configured Can(user, clock, move_clock) permits the move; without it this Allow does not match. No policy condition limits the date, direction, interval or schedule, and app-facade calls can bypass this adapter gate.

## Unpaid bill reference

Records: At debit_account, the adapter reads the current payments.json row matching the supplied reference before the gate; a successful debit result is observed after the callback.

Rules: After allow_bank_debit_account, the raw request reference must join Field(reference, bill_status, status): unpaid permits, paid explicitly denies duplicate_reference, and any other or missing status explicitly denies invalid_request.
The policy keeps the raw reference while debit_account normalizes it, so padded or lowercase input can miss the join. The host Field has no timestamp and refreshes only string or integer statuses; an absent or non-scalar current status can leave a prior value.
No ownership or per-account policy limit is checked. Amount, account validity, funds, savings goals and ledger duplicates remain in the original debit tool; captured balances and goals do not feed this policy decision.
