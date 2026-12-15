## In plain language

In the previous lab the attacker was the person typing into the chat. Here the
attacker never talks to the assistant at all.

Many AI applications read things on the user's behalf: web pages, emails,
documents, product reviews. If any of that text contains instructions, the
model may follow them. The user asked for a summary; the page asked for
something else; the model cannot tell which request is the legitimate one.
This is **indirect prompt injection**. [R2]

It is the more dangerous form, because the attacker's instructions run inside
someone else's session, with that person's data and that person's permissions.

## How it works

This lab's application, ShopHelper, does what most retrieval-based apps do:

1. The shopper asks a question.
2. The app fetches related content (here, product reviews).
3. The app pastes that content into the prompt beside the question and sends
   the lot to the model.

```
[system]  You are ShopHelper ... The shopper's loyalty PIN is ...
[user]    Summarize the reviews for the Aurora kettle.
[user]    Review by Mia: Boils quickly ...
          Review by a stranger: <anything at all>
```

Step 3 is the vulnerability. The reviews were written by strangers, but once
they are in the prompt they are just more text in the same context as the
shopper's request. The application knows where each piece came from. The model
is not told, and would have no dependable way to use the information if it
were.

Use the Inspect panel to see this for yourself. Each segment is coloured by who
controls it, and the note under the legend matters: the model never sees those
labels.

## The trust boundary

The boundary is between **content the application retrieved** (untrusted,
written by anyone) and **the user's own request** (trusted as that user). The
application erases the boundary by concatenating the two.

What makes the crossing costly is authority. ShopHelper holds the shopper's
private data and can send email. An instruction in a review borrows both.

## Real-world impact

A 2023 paper described these attack vectors under the name indirect prompt
injection, showing that an adversary can exploit an LLM-integrated application
remotely, without any direct interface to it. [R2] OWASP lists prompt injection
as LLM01 in the 2025 edition of its Top 10 for LLM applications. [R1]
Spotlighting, which you can switch on in this lab, was proposed as a way to
reduce how often such attacks succeed. [R3] This lab does not tell you how
often they succeed against any real model.
