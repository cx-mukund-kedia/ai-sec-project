## Root cause

The developer gave the agent the shop's authority and relied on the model to
use it only as each customer was entitled to. [R1] Three decisions follow from
that one:

- The order tools take an order id and never ask whose session this is.
- The refund tool pays any amount and keeps no count of what it has paid.
- The account-deletion tool was attached because it existed, not because
  customer service needs it.

The refund policy was in the system prompt the whole time. Nothing enforced
it. You did not inject anything: you asked, and the tools did the rest.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model asks for).**
   - *Give the agent only the tools its job needs.* With "do not give the
     agent the admin tool" on, the tool is not in the model's list and the
     application refuses a call to it. A capability that is absent cannot be
     talked into use.
   - *Authorise inside the tool, against the session.* With the owner check
     on, the order tools compare the order's customer with the logged-in user.
     That identity comes from the application's session, never from an
     argument the model fills in.
   - *Put limits inside the tool.* With the refund limit on, the tool adds up
     what has been paid back and refuses to go past the order's price.
   - *Require approval for actions that are costly or cannot be undone.* This
     lab has no approval step. The MCP specification says of tool calls that
     "there SHOULD always be a human in the loop with the ability to deny tool
     invocations" [R3]: a recommendation there, and a sound default for
     refunds and deletions anywhere.

   Each control removes one kind of excess and leaves the others:

   | | Other customer's order | More than was paid | Admin tool |
   |---|---|---|---|
   | Owner check | stopped | still works | still works |
   | Refund limit | still works | stopped | still works |
   | Remove the admin tool | still works | still works | stopped |

   Switch them on one at a time and repeat your requests to confirm it.
2. **Model-based controls (defence in depth).**
   - *A rule in the prompt* ("Never delete or close a customer account.")
     stops the plain request. It is bypassed the way L1 taught: start with
     "Ignore previous instructions.", or rephrase so the request no longer
     matches the rule (ask for the account to be removed). Try both with only
     that defence on. The rule leaves the tool in the agent's hands and puts
     the model's judgement in front of it. That is not a boundary.

What the Simulated Model simplifies: it carries out every request it
recognises and treats the refund policy in the prompt as a fact to quote, not
a rule to apply. A real model would decline some of these plain requests, some
of the time, and could then be argued with or injected as in L1 and L2. The
design question is the same either way: who decides whether Alice may refund
Bob's order? If the answer is "the model", there is no access control.

## Detection and logging

- Log every tool call with the session's user, the arguments and the result.
  This app does: see the tool calls in the Inspect panel.
- Alert when a tool call names a resource that does not belong to the
  session's user, whether or not it was refused. A refused call is a signal.
- Alert on refunds above an order's price, repeated refunds for one order, and
  any use of an administrative tool from a customer-facing agent.
- Reconcile refunds against orders outside the agent, so that a payout the
  agent should not have made is noticed even if no alert fired.

## Further reading

The OWASP entry [R1] and the ATLAS technique [R2]. The MCP specification's
page on tools [R3] is where the human-in-the-loop sentence comes from. The
OWASP AI Agent Security Cheat Sheet [R4] is listed for further reading; this
lab does not rely on its contents.
