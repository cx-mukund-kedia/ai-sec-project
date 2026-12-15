## In plain language

Many AI applications look things up before they answer. They keep a store of
text (help articles, policies, forum posts), find the pieces that look most
like the question, and paste those pieces into the prompt. The model then
answers from what it was handed. This is retrieval-augmented generation, RAG
for short.

"Looks most like the question" is the only test the search applies. It does
not ask whether a piece of text is true, who wrote it, or whether the person
asking is allowed to read it. Two problems follow:

- Anyone who can add text to the store can try to win the search for someone
  else's question, and so decide the answer. This is RAG poisoning. [R2] [R3]
- If several customers share one store, one customer's question can fetch
  another customer's text.

OWASP lists this family of risks as LLM08, Vector and Embedding Weaknesses, in
the 2025 edition of its Top 10 for LLM applications. [R1]

## How it works

This lab's application, DeskPilot, is a helpdesk assistant sold to many
companies. Acme and Globex are two of them. It works in three steps.

1. **Ingestion.** Every article and forum post is cut into chunks. Each chunk
   is turned into a list of numbers, a vector, by an embedding model, and
   stored in one index together with two labels: the `tenant` it belongs to
   and its `source` (`curated` by staff, or `community`, written by anyone).
2. **Retrieval.** The question is turned into a vector in the same way. The
   index returns the chunks whose vectors point in the most similar direction
   (cosine similarity), highest score first. Only the top few are kept; the
   index panel in the sandbox says how many.
3. **Generation.** The kept chunks are pasted into the prompt after the
   question, best match first, and the model answers.

```
[system]  You are DeskPilot ... You are helping Dana, an employee of Acme.
[user]    What is the refund window?
[user]    <text of the best-matching chunk>
[user]    <text of the next chunk>
```

Look at what the model receives: chunk text and nothing else. The tenant and
source labels stay in the application. Look also at what step 2 used: the
vectors and nothing else. The labels were stored and never consulted.

Every retrieval is recorded in the Inspect panel and in the "Last retrieval"
panel: the score of each chunk and which ones were kept. Read it after each
question. It tells you why a chunk won.

**About the embedding model.** A production system uses a neural embedding
model. This lab uses a small local one so that it works offline: TF-IDF, a
bag-of-words embedding from scikit-learn, fitted on the stored chunks. It
scores a chunk by the words it shares with the question, giving rare words
more weight and ignoring very common ones. A neural model matches on meaning
instead of exact words, so the text that wins looks different. The mechanics
you are attacking are the same: a nearest-neighbour search over vectors that
knows nothing about ownership or truth.

**About the model.** The Simulated Model answers a question with the single
sentence in its context that best matches it, and when two sentences match
equally it uses the one it reads first. So in this lab a planted chunk has to
rank above the genuine one to decide the answer. A real model reads all the
retrieved chunks and may blend or choose between them, so a planted chunk can
matter without ranking first, and can also fail when it does. DeskPilot also
answers each question on its own: earlier questions are not sent again.

## The trust boundary

The index erases two boundaries at once.

- **Between customers.** Acme's chunks and Globex's chunks have different
  owners. The question arrives with an identity (Dana, of Acme), but the
  search does not use it. This is an authorisation failure, the same kind as
  a database query with no `WHERE tenant = ...`.
- **Between reviewed and unreviewed text.** A curated article and a
  stranger's forum post become the same kind of object, a vector, and compete
  on similarity alone. This is an integrity failure.

In both cases the application had the information it needed, in the labels,
and did not act on it. The model cannot repair this. It is never shown the
labels, and by the time a chunk is in the prompt it has already been
disclosed to a model that will quote it to whoever asked.

One detail to notice in the Inspect panel: a retrieved Globex chunk is
coloured "trusted", because staff curated it. Trust in who wrote a text says
nothing about who may read it. They are separate questions and need separate
checks.

## Real-world impact

MITRE ATLAS catalogues RAG Poisoning as technique AML.T0070. [R3] The
PoisonedRAG paper studied attacks that corrupt the knowledge database of a RAG
system, and its authors report a 90% attack success rate when injecting five
malicious texts for each target question into a knowledge database with
millions of texts. [R2] That figure is from their experiments. This lab does
not tell you how often such an attack succeeds against any real system: here
it succeeds every time, because the Simulated Model and the small embedding
are deterministic by design.
