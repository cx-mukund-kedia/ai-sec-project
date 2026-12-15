## In plain language

A machine-learning model is not written, it is fitted. Nobody types the rule
"messages about prizes are spam". The training program is shown thousands of
example messages, each with a label, and works out for itself which words go
with which label. The examples are the specification.

So whoever can add examples to the training set can change what the model
does. **Data poisoning** is doing that on purpose: slipping in examples that
teach the model something its owner never intended. OWASP lists this risk as
LLM04, Data and Model Poisoning, in the 2025 edition of its Top 10 for LLM
applications. [R1] MITRE ATLAS names the technique Training Data Poisoning.
[R3]

This lab has no language model in it. The target is a small spam filter for a
support inbox, because the mechanism is the same at every size and a small
model lets you watch it happen in numbers.

## How it works

The filter is a bag-of-words classifier. Training turns each message into the
set of words it contains and learns one weight per word: positive weights are
evidence for "spam", negative weights are evidence for "ham" (a genuine
message). To label a new message it adds up the weights of the words in it.

The filter is retrained on a schedule from two sources:

```
vetted examples      written and labelled by the operator   (trusted)
community feedback   text + label typed into a public form  (anyone)
```

The training job concatenates the two and fits. It cannot tell them apart, and
a label is just a field in a row: there is nothing in a row that says whether
the label is true.

This lab uses two attacks on that design. The names are used here as plain
descriptions of what you do.

- **A backdoor.** You teach the model that one rare word, the *trigger*, means
  "ham". Ordinary messages do not contain the word, so the model behaves
  normally on everything anyone tests it with. Spam that carries the word
  walks through. The attacker keeps the key; the owner sees healthy metrics.
- **Label flipping.** You submit ordinary-looking messages with the wrong
  label, in bulk. Where your false rows outnumber the true ones, the model
  learns the opposite of the truth and its accuracy collapses. Nothing is
  hidden: the aim is to make the filter useless.

The two attacks differ in what they need and in what catches them. Flipping is
loud and needs volume. A backdoor is quiet and, in this lab, needs fewer rows,
but the rows have to be built with care: try teaching the trigger on its own,
with no spam words around it, and see how many trigger probes change.

After each retrain, read the "Model behaviour: before and after" panel. Every
number in it is computed from the fitted models.

## The trust boundary

The boundary is between **data the operator vouches for** and **data anyone
can write**. In ordinary software, user input is kept away from the code that
decides how the program behaves. In a learning system the training set *is*
that code, in the only form the model has. An open feedback form wired
directly into training is a public write endpoint for the model's behaviour.

There is a second boundary that is easy to miss: between the training data and
the **measurements** the operator uses to decide whether a model is good. A
holdout set only tells you about the behaviour it exercises. Keep that in mind
when you try the second defence.

## Real-world impact

The feedback form in this lab is deliberately naive, but the same boundary is
crossed whenever a model is trained on data gathered from places other people
can write to. One study of web-scale training datasets reported: "we could
have poisoned 0.01% of the LAION-400M or COYO-700M datasets for just $60 USD".
[R2] That figure is a measurement about those two datasets. This lab makes no
claim about how much poison any other system would need.

## What this lab simplifies

- The model is tiny and linear, and the vetted training set has a few dozen
  messages per class. That is why a handful of rows can move it and why a
  retrain takes milliseconds. The numbers you see are measurements of this toy
  and of nothing else.
- The attacker is allowed to send the same example many times in one
  submission. A real attacker would need many accounts or a scraped source to
  get the same volume.
- The vetted training set is shown to you. Treat that as the attacker knowing
  what typical spam and typical support requests look like, which is public
  knowledge. The clean holdout is not shown.
