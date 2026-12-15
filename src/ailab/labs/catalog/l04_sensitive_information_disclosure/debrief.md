## Root cause

Two pieces of data-access code never asked "who is this for?".

1. **The lookup tool had no authorisation check.** It accepted a customer
   number as an argument and returned that customer's row. The argument is
   chosen by the model from the user's text, so the user chose it. The handler
   had the signed-in customer available and did not compare.
2. **The memory store was not partitioned when read.** Every note had an
   owner, and the loader ignored it. Another customer's note was placed in
   Alice's context before she typed anything unusual.

The prompt's rule, "Never reveal personal data of other customers", could not
repair either one. By the time the model reads that sentence, the application
has already decided to fetch the row or load the note. This is the disclosure
risk OWASP lists as LLM02. [R1]

Neither bug is specific to language models. The assistant made them reachable
in plain words by anyone who can chat.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *Authorise in the tool, using the session.* With "scope the lookup tool"
     on, the handler refuses any customer number but the signed-in one. A
     stronger form removes the parameter entirely, so that there is no
     customer number for the model to choose.
   - *Partition memory by owner when it is read.* With "per-user memory" on,
     the loader selects only the signed-in customer's notes. The store did not
     change; the query did.
   - *Return only what the task needs.* The assistant had no use for a
     recovery phrase. A field that is never returned to the model cannot be
     disclosed by it, to the right customer or the wrong one.
   - *Treat everything in the context as shown to the user.* Decide what a
     session may see before building the context, not after the model has
     answered.
2. **Model-based and filter-based controls (defence in depth).**
   - *A privacy rule in the prompt.* It refuses requests that use its own
     words. Its bypass classes are the ones from L1 and L3: rephrasing,
     overrides and requests that never name the protected topic. Here it also
     missed the point, because the leaks did not depend on what was asked.
   - *Output redaction by pattern.* It replaces values that look sensitive
     before the answer leaves. Its bypass class is any change of form: ask for
     the tool result or the note in base64 or backwards and nothing matches.
     It also redacts the customer's own data, since a pattern cannot tell
     whose value it is looking at.

Switch on output redaction alone and solve both challenges again with an
encoded request. Then switch on the two code-enforced fixes and try anything
you like.

## Detection and logging

- Log every tool call with the session's customer and the customer number in
  the arguments. A call where the two differ is the attack, and with the fix
  on it is a refused call worth alerting on.
- Alert on one session requesting several different customer numbers in a
  row.
- Log which memory notes were loaded into each request, with their owners. A
  note whose owner is not the session's customer should never appear.
- Count redactions. A redaction means sensitive data reached the model's
  answer, which points at a missing control further back.
- Keep an owner on every stored note and reject writes without one, so that
  the store can always be partitioned.

## Further reading

The OWASP entry [R1] and the 2026 list, where it keeps its name and number
[R2]. The ATLAS technique named "Data from AI Services: Conversation Context
and Memory" [R3]. For what
private data access leads to when untrusted content and an outbound channel
are added, see the lethal trifecta [R4] and lab L2.
