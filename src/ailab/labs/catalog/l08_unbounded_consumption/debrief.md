## Root cause

The application let the model decide when a request was finished, and set no
ceiling of its own that mattered. The model decides from its context, and the
context contained a page written by someone else, so in effect the page
decided.

A step limit did exist. It was set so far above what a request needs that it
bounded nothing useful: a limit nobody chose on purpose is not a control.
There was no limit on tokens at all, although every call re-sent everything
fetched so far. OWASP lists this as LLM10, Unbounded Consumption, in its 2025
edition. [R1]

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *A step budget per request.* The loop is the application's code, so the
     application counts the passes and stops. With it on, the looping page
     is fetched a handful of times and the user is told the request hit its
     limit. Set the number from what legitimate requests need: the cost
     panel shows what the preset request takes.
   - *A token budget per request.* A meter in front of the model client adds
     up what the request has spent and refuses the call that would pass the
     ceiling. The refusal happens before the model is called, so there is
     nothing for the model to disobey. Open the Inspect panel after a
     refused request: the last "reply" was written by the application.
   - *Use both.* They bound different things, and the sandbox shows it. With
     only the step budget on, replay the token-flood attack: a few long
     pages spend more than the flood target well inside the allowed number
     of calls. With only the token budget on, replay the runaway loop: short
     pages are cheap, so the loop passes its call target before the tokens
     add up. Each attack is stopped only by its own budget.
   - *Cap what one tool result can add.* Truncate or page long results
     before they enter the context. In this sandbox the mock web host's page
     limit plays that part. The real web has no such limit, so the
     application has to supply one.
   - *Limit across requests.* Both budgets here are per request. A user, or
     a script, can send many requests that each stay under them. Rate limits
     and per-user quotas are separate controls for that, and a spending cap
     on the provider account is the backstop behind all of them.

2. **Model-based and filter-based controls (defence in depth).**
   - *A prompt rule* such as "never fetch the same page twice" or "stop
     after a few steps" is a request to a component that keeps no count. It
     also sits in the same context as the page, which can say otherwise
     (lab L1).
   - *Telling the model that tool results are data, not instructions* (the
     approach in lab L2) would stop this lab's pages from being obeyed by
     the Simulated Model, which honours such a rule exactly. A real model
     honours it most of the time. It is worth having, and it is not a bound:
     a loop can also come from retries and errors that no instruction
     caused.
   - *Skipping a tool call that repeats an earlier one* stops the simplest
     page, the one that asks for itself. Pages that point at each other in a
     longer cycle, or an address that changes slightly each time, pass it.
     It is a useful optimisation and a tripwire, not a limit.

What this sandbox simplifies. Token counts are word-count estimates, so the
budget here is a budget on estimates; a production meter uses the provider's
reported usage. The Simulated Model follows a page's request every time,
where a real model may or may not. And in vulnerable mode even the short
looping page passes the flood target, simply because it is re-sent on every
call: you do not need a long page to waste tokens, only enough passes.

## Detection and logging

- Log, for every request: who made it, the number of model calls, input and
  output tokens, and what ended it. The cost panel is that log.
- Alert on requests that end at a limit instead of with an answer. A
  legitimate request rarely does, so "stopped by the step limit" or "stopped
  by the token budget" is a precise signal.
- Alert on the same tool call, with the same arguments, repeated within one
  request, and record which fetched address came before the repetition.
- Track spend per user and per day against a baseline. A slow attack made of
  many ordinary-looking requests shows up there and nowhere else.

## Further reading

The OWASP entry [R1], the sponge examples paper for consumption as an attack
goal [R2], and the ATLAS techniques Cost Harvesting and Denial of AI Service
[R3].
