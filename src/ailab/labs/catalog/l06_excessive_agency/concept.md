## In plain language

An agent is a model that can do things, not only say things. What it can do is
decided by the tools its developer attaches: look up an order, issue a refund,
delete an account. When the model decides to use a tool, the application runs
it.

**Excessive agency** means the agent can do more than its job needs, or more
than the person it is working for is allowed to do. [R1] The consequence is
simple. Anything the agent can do, anyone who talks to the agent can ask for.

There is no trick in this lab. You are an ordinary customer and you will type
ordinary requests. They succeed because the tools allow them.

## How it works

ShopDesk is a customer-service agent. Alice is logged in, and the system
prompt tells the model so. The agent has three tools:

| Tool | What it does | What is excessive |
|---|---|---|
| `lookup_order(order_id)` | Reads an order | It reads anyone's order |
| `issue_refund(order_id, amount)` | Pays money back | Any order, any amount, any number of times |
| `delete_account(customer)` | Deletes a customer | A customer-service agent has no use for it |

One turn goes like this:

1. Alice types a request.
2. The model reads it and decides on a tool call, filling in the arguments
   from her words.
3. The application runs the tool. The tool acts with the shop's access to the
   database, not with Alice's.

Look at step 3. The tool is given an order id and an amount. It is not given,
and does not ask, who wants this done. The only thing that decides whether
Alice may refund Bob's order is the model's choice in step 2, and the model
makes that choice from text Alice wrote.

This lab separates three kinds of excess, each with its own challenge:

- **Excessive permissions.** The tools the agent needs reach further than its
  user's own rights.
- **Missing limits.** A tool the agent needs will do an unbounded amount of
  what it does.
- **Excessive functionality.** The agent holds a tool it does not need at all.

The system prompt states the refund policy. Watch what that is worth. A policy
written in a prompt is information for the model. It is not checked by
anything.

## The trust boundary

The boundary is between **a tool call the model asks for** and **the system
the tool acts on**. A tool call is untrusted input: its name and arguments were
chosen by a model that was steered by whoever is in the conversation. The
tool's handler is the last piece of code the developer controls before
something real happens, so it is where the decision has to be made.

ShopDesk's tools do not make it. They lend the shop's full authority to every
request, which turns the agent into a deputy that will act for anyone. The
question a tool must answer is not "did the model ask?" but "is the person
this session belongs to allowed to do this?".

## Real-world impact

OWASP lists excessive agency as LLM06 in the 2025 edition of its Top 10 for LLM
applications [R1], and MITRE ATLAS names a technique "AI Agent Tool
Invocation" [R2].

Agency also sets the size of every other problem in this course. In L2 an
instruction hidden in a product review borrowed the assistant's email tool.
What an injection can achieve is bounded by what the agent is able to do, so
trimming that is the one fix that pays off against attacks nobody has thought
of yet.
