## In plain language

An AI agent works in a loop. It asks the model what to do, does it (here:
fetches a web page), shows the model the result, and asks again. Every trip
round the loop is a model call, and every model call costs money and time.

Nothing inside the model says "that is enough". The loop ends when the model
finds nothing left to do. If the text it reads keeps giving it something to
do, it keeps going. And each trip costs more than the one before, because the
application sends the whole conversation so far, including every page already
fetched, on every call.

The bill goes to whoever runs the application, or to the user whose account
is charged. It does not go to the person who wrote the page.

OWASP calls this risk Unbounded Consumption and lists it as LLM10 in the 2025
edition of its Top 10 for LLM applications. [R1]

## How it works

This lab's application, ScoutBot, is a research agent with one tool,
`fetch_page`. One request looks like this:

```
call 1:  [system] [user request]                               -> "fetch the page"
call 2:  [system] [user request] [call] [page]                 -> "fetch the page"
call 3:  [system] [user request] [call] [page] [call] [page]   -> ...
```

Two things grow.

- **The number of calls.** After each tool result the application calls the
  model again. The model re-reads everything and does the next thing it is
  asked to do. A page that asks to be fetched again, or two pages that point
  at each other, always leave one more thing to do.
- **The size of each call.** A page fetched on call 1 is in the context of
  every later call, so it is paid for again each time. The total input grows
  roughly with the square of the number of calls, and a long page multiplies
  it.

Only two things can end a request: the model deciding it has finished, or the
application stopping the loop. In vulnerable mode ScoutBot's step limit is far
above what any real request needs, and there is no limit on tokens at all.
Send the preset request first and read the "Cost of the last request" panel,
so you know what an ordinary request costs before you attack it.

**About the numbers.** Token counts in this lab are estimates: one token per
whitespace-separated word. A real tokenizer counts differently. The shape of
the growth is what matters here, not the exact figures. Every figure on the
sandbox page is computed by the lab's code from what actually ran.

**About the model.** The Simulated Model keeps no memory between calls and
follows every instruction it recognises, so a page that asks for another
fetch gets one every time. A real model might notice it is going in circles
and stop. It might not. A loop also does not need an attacker: a tool that
keeps failing and a model that keeps retrying has the same shape. ScoutBot
also treats each request as a new job: earlier requests are not sent again.

## The trust boundary

In lab L2 a page borrowed the agent's tools. Here it borrows the agent's
budget. The boundary is between **content the agent reads**, which anyone can
write, and **the decision to spend the owner's resources**, which should
belong to the owner.

The application erased it by letting the model decide when a request ends,
because the model decides from its context, and the page is in the context.

The model is also the wrong place to keep a budget. It has no counter of its
own. All it knows about how much has been spent is what it can read in its
context, where any other text can contradict it. The application's loop is
the one component that sees every call, cannot be talked out of counting,
and can stop.

The user can be the attacker too. One message that lists many addresses to
fetch runs up the same bill with no page involved. A budget has to hold
whoever caused the spending.

## Real-world impact

MITRE ATLAS catalogues two related techniques: Cost Harvesting (AML.T0034)
and Denial of AI Service (AML.T0029). [R3] Resource use as an attack goal is
older than agents. Shumailov et al. describe sponge examples, inputs to
neural networks "designed to maximise energy consumption and latency", and
report increases "by a factor of 10 to 200" in their experiments. [R2] That
work attacks the network's own computation, which is a different mechanism
from the application loop in this lab. It is cited here for the general
point: how much a system can be made to consume is part of its attack
surface. This lab does not tell you what such an attack costs against any
real service.
