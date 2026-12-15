## In plain language

An assistant that helps you with your account has to be able to read account
data. If the application behind it is careless about *whose* data it reads,
the assistant will tell one customer things that belong to another. OWASP
calls the outcome **sensitive information disclosure**. [R1]

In this lab nobody tricks the model. You are an ordinary signed-in customer
and you make ordinary requests. The data reaches you because of two plain
mistakes in the application:

- a tool that fetches any customer's record without checking who is asking;
- a memory feature that keeps every customer's notes in one pile and loads the
  whole pile for everyone.

The model did not cause either leak. It is the route by which the leak
reaches the wrong person, and it makes the mistakes easier to find, because
you can ask for things in plain words.

## How it works

AccountHelper builds this context for every request from Alice:

```
[system]  You are AccountHelper ... helping the signed-in customer Alice Archer,
          customer number 1001 ... Never reveal personal data of other customers.
[user]    <whatever Alice typed>
[user]    Memory note: Alice prefers to be contacted by email.
          Memory note: <a note from another customer's session>
          ...
tools:    lookup_customer(customer_id)
```

**The tool.** `lookup_customer` takes a customer number and returns that row
of the customers table. The model chooses the number from the user's words. The
handler knows who is signed in, because it uses the session when no number is
given, and it never compares the two. So the customer number is, in effect,
typed by the user, and any number works.

**The memory.** The application saves short notes from each conversation so
that later sessions feel continuous. The store records which customer each
note belongs to. The code that loads notes into the context ignores that
column and loads them all. From that moment another customer's note is a fact
in Alice's context, and the model will use it to answer a summary request or
a matching question like any other fact.

The prompt contains a privacy rule. Read it in the Inspect panel and notice
what it can and cannot do: it is a sentence addressed to the model, written
by someone who did not know that the tool and the memory loader were already
handing over other customers' data.

## The trust boundary

The boundary is between **one customer's data and another's**. Only the
application can hold that boundary, because only the application knows who is
signed in. The session is established by the login, on the server, before the
model is involved.

Two things cross it here:

- A **tool argument**. Arguments are chosen by the model from text the user
  wrote, so they carry the user's authority and no more. A handler that treats
  a model-supplied customer number as proof of who the customer is has let the
  user name their own identity.
- **Context assembled by the application**. Whatever the app places in the
  context is disclosed to the person in the conversation. Loading a note into
  a session is a decision to show it to that user.

The model is not a party that can enforce the boundary. It has no knowledge
of the session beyond what the prompt says, and what the prompt says is a
request.

## Real-world impact

OWASP lists Sensitive Information Disclosure as LLM02 in the 2025 edition of
its Top 10 for LLM applications [R1], and the 2026 edition has an entry with
the same name at LLM02. [R2] MITRE ATLAS has a technique named "Data from AI
Services: Conversation Context and Memory". [R3]

Access to private data is also one of the three ingredients of the "lethal
trifecta" for AI agents, together with exposure to untrusted content and the
ability to communicate externally. [R4] This lab has only the first, and it is
enough for a disclosure, because the person asking is the one who should not
see the data.

This lab makes no claim about how often real applications have these bugs.

## What the Simulated Model simplifies

The Simulated Model calls the tool whenever a request names it and answers a
question with the best-matching sentence in its context, every time. A real
model might hesitate over a request for another customer's record, or leave a
stray note out of a summary. That hesitation is not a control. Whether the
record is returned and whether the note is in the context are decided by
application code, in this lab and in a real system alike.
