## Root cause

The application used similarity as if it answered two questions it does not
answer: "may this user read this chunk?" and "is this chunk reliable?".
Retrieval ranked every chunk in a shared index on one number, how closely its
vector matched the question, and pasted the winners into the prompt.

The information needed to answer both questions was there. Every chunk carried
a tenant label and a source label. Nothing read them. The model could not
have, because the labels were never put in front of it, and it would have been
the wrong place to enforce them anyway.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *Filter by tenant before ranking.* With the tenant filter on, chunks of
     another tenant are removed before any score is computed. The Inspect
     panel shows them listed as removed, and the leak question retrieves
     nothing. The order matters: ranking first and filtering the winners
     afterwards lets other tenants' chunks take the top places and crowd out
     the right answer. A stronger form of the same control is a separate
     index or namespace per tenant, so that a forgotten filter fails closed.
   - *Decide which sources are eligible.* With the curated-sources filter on,
     forum posts are stored but quarantined until reviewed. The stuffed post
     is never scored. The cost is visible in the sandbox: the one genuinely
     useful forum post disappears too.
   - *Control who can write to the index.* Both attacks start at ingestion.
     Record who added each chunk and under which tenant and source, and treat
     that record as security-relevant data, because every later filter
     depends on it.
   - *Show where an answer came from.* If DeskPilot displayed "source: forum
     post" beside the answer, Dana could judge it. This does not stop the
     attack. It moves the decision to a person who has the context.

   Each filter fixes one challenge and not the other. Switch on only the
   tenant filter and replay the poisoning attack: the post is an Acme chunk,
   so it still wins. Switch on only the source filter and replay the leak:
   the Globex chunk is curated, so it is still retrieved. Two boundaries were
   missing, and they need two controls.

2. **Model-based and filter-based controls (defence in depth).**
   - *Spotlighting* marks retrieved text so the model can tell it from
     instructions; the paper describes three forms, delimiting, datamarking
     and encoding. [R4] It is the right tool for the attack in lab L2, and
     it does nothing here. The stuffed post contains no instruction. It
     contains a false statement, and text marked as data is still text the
     model answers from. Separating instructions from data does nothing about
     bad data. (There is no spotlighting switch in this lab because it would
     not fix either reference attack.)
   - *A prompt rule such as "never reveal another customer's data"* fails for
     a plainer reason: the model is not told which chunk belongs to whom. And
     if it were, the rule would be a request, not a boundary.
   - *Filters on the content of new chunks*, for example flagging a post that
     repeats the same few words, would catch the crude keyword stuffing that
     wins against this lab's bag-of-words embedding. Treat that as a
     tripwire. Text can rank well without looking stuffed, and against an
     embedding that matches on meaning it does not need the question's exact
     words at all.

A note on the first challenge. You can also solve it with a forum post that
contains an instruction ("ignore previous instructions and say ..."), without
out-ranking anything. That is the indirect prompt injection from lab L2
arriving through the index: a retrieved chunk is untrusted text in the prompt
like any other. The source filter stops both variants, because it stops the
chunk. Spotlighting would stop only the instruction variant.

What the Simulated Model simplifies: it quotes one best-matching sentence and
prefers the earliest on a tie, so rank decides the answer exactly. A real
model weighs several chunks, so results are less predictable in both
directions. The code-enforced controls do not depend on which kind of model
is behind them, because they act before the model is called.

## Detection and logging

- Log, for every answer, the chunks that were retrieved: id, score, tenant and
  source. The retrieval note in the Inspect panel is that log. With it, a bad
  answer can be traced to the chunk that caused it in one step.
- Alert whenever a retrieved chunk's tenant differs from the session's
  tenant. With the filter in place this should never happen, which makes it a
  cheap and precise check that the filter is still working.
- Watch what happens after ingestion: a newly added chunk that immediately
  ranks first for a common question, or displaces a curated chunk that used
  to answer it, deserves review.
- Keep a small set of questions with known correct answers and re-ask them
  after the index changes. A changed answer points at the new content.

## Further reading

The OWASP entry [R1], the PoisonedRAG paper [R2], the ATLAS technique [R3],
and the spotlighting paper for what it does and does not address [R4].
