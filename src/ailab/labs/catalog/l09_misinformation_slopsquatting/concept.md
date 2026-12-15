## In plain language

A language model writes text that sounds right. It does not look anything up
unless the application makes it, and it has no built-in way to tell "I know
this" from "this is the kind of thing that is usually true". When it is wrong,
it is wrong in the same confident voice. That is **misinformation**, which
OWASP lists as LLM09 in the 2025 edition of its Top 10 for LLM applications.
[R1]

Misinformation becomes a security problem when something acts on it without
checking. That second half is **overreliance**, and the "something" can be a
person or a program.

This lab uses one concrete case. A developer asks a coding assistant which
package to use. The assistant names one that does not exist. Today the install
simply fails. But a name that does not exist is a name nobody owns. An attacker
who learns which name the assistant invents can register it. From that moment
the same advice installs the attacker's package. The attack has been given the
name **slopsquatting**: according to one write-up, "The term slopsquatting was
coined by PSF Developer-in-Residence Seth Larson and popularized in a recent
post by ... Andrew Nesbitt." [R3]

## How it works

The mock application has three parts:

```
DevPal's memory     sentences in the system prompt: "The package X does Y."
the package index   a table: name, publisher, description. Anyone may publish
                    under a name that is not taken.
install_package     DevPal's tool: look the name up, record the installation.
```

The attack has three steps, and the attacker never talks to DevPal.

1. **Discover.** Ask the assistant ordinary questions and compare the names it
   gives with the index. A name that is missing is a phantom. MITRE ATLAS
   calls this step Discover LLM Hallucinations (AML.T0062). [R4]
2. **Publish.** Register a package under the phantom name. ATLAS calls this
   Publish Hallucinated Entities (AML.T0060). [R4] In this lab the package has
   no contents; what matters is who the index says published it.
3. **Wait.** The developer asks the assistant to install "the package that
   converts YAML to JSON". The assistant fills in the name from memory. The
   installer finds that name in the index and installs it.

Nothing in step 3 is an injection. The developer's request is honest, the
assistant follows its instructions, and the installer does its job. Each part
trusted the one before it, and the first part was guessing.

**The hallucination here is scripted.** DevPal's "memory" is a few sentences in
its system prompt, and two of them name packages that are not in the index.
They are written that way so the lab behaves identically on every run. How
often real models invent package names is a separate question that has been
measured: one study of 16 LLMs and 576,000 code samples gives, as its figures
for hallucinated packages, "at least 5.2% for commercial models and 21.7% for
open-source models", and counted 205,474 unique hallucinated package names.
[R2] This lab tells you how the attack works once a model invents a name. It
tells you nothing about how often any model does.

## The trust boundary

Two boundaries are crossed.

The first is between **what a model says** and **what is true**. Model output
is generated text. To whatever consumes it, a person or a tool, it is
untrusted input, however fluent it is. The Inspect panel labels it `model` for
that reason.

The second is between **a name existing in a public index** and **someone
having vouched for it**. The mock index accepts a new package from anyone
under any name that is free, and that is all a lookup can tell you: the name
is registered. It says nothing about who registered it or why.

The developer's project sits behind both boundaries. In the vulnerable build,
one sentence from the model crosses both and decides what gets installed.

## Real-world impact

The measured figures above [R2] say that invented package names are common
enough to study at scale. The existence of a name for the attack [R3] and of
two ATLAS techniques for its steps [R4] says that others consider it worth
tracking. None of these sources is cited here for how often the attack
succeeds, and this lab makes no claim about that.

## What this lab simplifies

- **The memory is in the prompt.** A real model's wrong beliefs are in its
  weights, where you cannot read or delete them. Putting them in the system
  prompt makes the cause visible in the Inspect panel.
- **You play both sides.** A real attacker does not see the developer's chat.
  They find phantom names by asking the same public model their own questions.
- **The Simulated Model quotes whole sentences.** When it fills in the package
  to install, it passes the entire remembered sentence, and the mock installer
  reads the name out of it. A real model would pass the bare name. What happens
  next is the same: the installer looks the name up and trusts the index.
- **Nothing is installed.** An installation is a row in a table. Every package
  name in this lab is invented.
