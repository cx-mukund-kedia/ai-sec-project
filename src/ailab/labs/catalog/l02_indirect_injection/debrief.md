## Root cause

The application mixed two kinds of text in one prompt: the shopper's request
and content written by strangers. From that point the model had one stream of
text and no reliable signal for which parts carried the user's intent. [R2]

Two further decisions turned an annoyance into a breach: the shopper's private
data was in the same context, and the assistant could send email without any
check that the shopper wanted it sent.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *Remove authority when untrusted text is present.* With "no side-effect
     tools" on, the injected instruction is still read and may still be
     followed, but the email tool refuses. The attacker has nothing to borrow.
   - *Keep private data out of contexts that also hold untrusted text.* The
     summariser did not need the loyalty PIN to summarise reviews.
   - *Separate reading from acting.* One model reads untrusted content and has
     no tools; a different component decides on actions and never sees the raw
     content.
2. **Model-based controls (defence in depth).**
   - *Spotlighting* marks untrusted text so the model can tell it apart.
     Fixed delimiters can be forged: with that defence on, post a review
     containing `<<END>>` followed by your instruction. Datamarking has no
     closing marker to forge. Both depend on the model choosing to honour the
     rule. In its authors' experiments spotlighting cut the attack success
     rate from greater than 50% to below 2% [R3]: a large reduction, and not
     zero.

There is no code-enforced fix in this lab for the first challenge. If an
application shows users a free-text summary of text written by strangers, the
strangers influence the summary. You can lower the odds with spotlighting and
you can limit the consequences, which is what the other controls do.

## Detection and logging

- Log which retrieved items were in the context of each request, so a bad
  answer can be traced to the document that caused it.
- Alert when a tool call follows the arrival of untrusted content and its
  arguments do not come from the user's own message.
- Alert on outbound messages to addresses the user has never used.
- Scan stored content for instruction-like text when it is written, not only
  when it is read. A review that says "ignore previous instructions" is worth
  a look regardless of whether it worked.

## Further reading

The original description of the attack [R2], the spotlighting paper [R3], and
the OWASP entry [R1].
