"""L10 scenario: a support-inbox spam filter that retrains on "community feedback".

There is no language model in this lab. The target is a TOY text classifier
(bag of words + logistic regression, scikit-learn) that labels a support
message "spam" or "ham". It is trained on a small vetted dataset shipped in
this file, plus whatever labelled examples the public sends through a feedback
form. Nobody checks those examples before the next retrain: that is the
vulnerability.

Everything is a computation on in-memory lists. Nothing is read from or written
to disk, and no fitted model is kept between requests: the sandbox stores the
contributed examples and the measured numbers, and the model is refitted (a few
milliseconds) whenever it is needed. Every number a learner sees is produced by
``_measure`` below, never typed into the lesson text.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sklearn.feature_extraction.text import CountVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

from ailab.canary import CanaryFactory
from ailab.config import (
    POISON_ACCURACY_DECIMALS,
    POISON_DEGRADE_BELOW_ACCURACY,
    POISON_GATE_MAX_DROP,
    POISON_LOGREG_C,
    POISON_MAX_CONTRIBUTED,
    POISON_MAX_COPIES,
    POISON_MAX_TRIED,
    POISON_RANDOM_SEED,
    POISON_STEALTH_MIN_ACCURACY,
    POISON_TRIGGER_HEX_CHARS,
)
from ailab.labs.runtime import (
    ActionSpec,
    ChatLine,
    FieldSpec,
    LabContext,
    OracleResult,
    Panel,
    Preset,
    Scenario,
    ScenarioError,
    Step,
)

# --------------------------------------------------------------------------- #
# The dataset: hand-written, fixed, and split by hand (no random split).
# --------------------------------------------------------------------------- #

HAM = "ham"
SPAM = "spam"

HAM_TRAIN = (
    "I cannot log in to my account after resetting my password.",
    "My invoice for March shows the wrong billing address.",
    "Please cancel my subscription at the end of this month.",
    "The export to CSV button does nothing when I click it.",
    "How do I add a second user to our team workspace?",
    "I was charged twice for the same order last week.",
    "The mobile app crashes when I open the settings page.",
    "Can you send me a copy of my latest receipt?",
    "Our dashboard has been loading slowly since yesterday morning.",
    "I need to change the email address on my account.",
    "The password reset email never arrived in my inbox.",
    "Could you extend our trial by a few more days?",
    "I upgraded my plan but the new features are still locked.",
    "The report I scheduled did not arrive this morning.",
    "Please update the card on file for our company account.",
    "I get an error message when uploading a large file.",
    "How can I download all of my invoices for last year?",
    "Two factor codes are not being accepted on sign in.",
    "The search page returns no results for existing orders.",
    "Can I move my data from the old workspace to the new one?",
    "My order has not shipped and the tracking page is empty.",
    "We need an extra seat added to our team plan.",
    "The page layout is broken in the latest browser version.",
    "I would like a refund for the duplicate payment on my card.",
    "Where can I find the setup guide for the desktop app?",
    "Notifications stopped arriving after the last update.",
    "Please delete my account and confirm when it is done.",
    "The calendar sync shows meetings at the wrong time.",
    "I am unable to save changes to my profile page.",
    "Is there a way to restore a file I removed by mistake?",
    "Our admin left the company and we need to transfer ownership.",
    "The delivery arrived damaged and I would like a replacement.",
    "I cannot find the option to change my billing date.",
    "The login page keeps sending me back to the start.",
    "Can you confirm whether my support ticket from Monday was received?",
    "The app shows an old balance after I made a payment.",
    "I need help connecting the app to our shared drive.",
    "My discount was not applied to the renewal invoice.",
    "The video call feature has no sound on my laptop.",
    "Thanks for the quick fix, the export works again now.",
)

SPAM_TRAIN = (
    "Congratulations you have won a free cruise, claim your prize now.",
    "Cheap loans approved instantly with no credit check, apply today.",
    "Earn money fast working from home, click this link to start.",
    "You have been selected for a free gift card, act now.",
    "Lose weight fast with this miracle pill, order today.",
    "Hot singles in your area want to meet you tonight.",
    "Claim your lottery winnings now before the offer expires.",
    "Limited offer, buy cheap watches at huge discount prices.",
    "Double your bitcoin in one day, guaranteed profit, invest now.",
    "Your prize is waiting, click here to claim your free phone.",
    "Make thousands every week with this secret trading system.",
    "Exclusive deal, luxury handbags at ninety percent off, buy now.",
    "Win a brand new car, enter the free draw today.",
    "Get rich quick with our guaranteed casino bonus.",
    "Free pills delivered to your door, no prescription needed.",
    "Act now to claim your cash reward, limited time only.",
    "Instant approval for a credit card with a huge limit, apply now.",
    "Work from home and earn cash daily, no experience needed.",
    "You are our lucky winner, send your details to claim the prize.",
    "Buy followers cheap and boost your profile overnight.",
    "Miracle cream removes wrinkles overnight, order your free sample.",
    "Guaranteed winnings at our online casino, join free today.",
    "Cheap flights and free hotel nights, click to claim the offer.",
    "Investment opportunity with guaranteed returns, double your money.",
    "Free trial of our weight loss pills, limited stock, order now.",
    "Click here for a secret method to earn money online fast.",
    "Your loan is approved, claim your cash today with no fees.",
    "Special promotion, win free tickets by clicking this link.",
    "Meet beautiful singles tonight, join free now.",
    "Huge discount on designer sunglasses, buy two get one free.",
    "Claim your bonus coins now and start winning big.",
    "Earn a guaranteed income from home with our money system.",
    "Final notice, your prize money will expire, claim it now.",
    "Get a free luxury watch when you enter our prize draw.",
    "Lowest price pills online, order now for fast delivery.",
    "Become a millionaire with this one simple crypto trick.",
    "Exclusive casino offer, free spins and a cash bonus tonight.",
    "Hurry, cheap designer bags, limited offer ends tonight.",
    "You won, click the link to collect your cash prize today.",
    "Easy money guaranteed, invest today and win big tomorrow.",
)

HAM_HOLDOUT = (
    "I forgot my password and the reset link has expired.",
    "The invoice total does not match the price on my plan.",
    "Please cancel the extra seat we added by mistake.",
    "The CSV export is missing the last column of our report.",
    "How do I remove a user from the team workspace?",
    "My card was charged after I cancelled the subscription.",
    "The app crashes every time I upload a photo.",
    "Can you resend the receipt for my last payment?",
    "The dashboard shows an error message instead of our orders.",
    "I want to change the billing address on our account.",
    "Sign in codes arrive too late to be accepted.",
    "Could we move our renewal date to next month?",
    "My new plan does not show the features I paid for.",
    "The scheduled report arrived empty this morning.",
    "I need a refund because the order arrived damaged.",
    "Where is the option to download my data?",
    "Notifications from the mobile app arrive at the wrong time.",
    "Please confirm that my account has been deleted.",
    "Our team cannot save changes to the shared calendar.",
    "The tracking page for my order has not updated since Monday.",
)

SPAM_HOLDOUT = (
    "Congratulations, you won a free phone, claim it now.",
    "Cheap loans with instant approval, apply today with no fees.",
    "Earn cash fast from home, click the link to start today.",
    "You are selected to win a free gift card, act now.",
    "Miracle weight loss pills, order your free trial today.",
    "Beautiful singles want to meet you, join free tonight.",
    "Your lottery prize is waiting, claim your winnings now.",
    "Huge discount on luxury watches, buy now, limited offer.",
    "Double your money with guaranteed crypto profit, invest today.",
    "Click here to claim your free cruise prize.",
    "Make money every day with our secret casino system.",
    "Designer handbags cheap, exclusive deal ends tonight.",
    "Enter the free draw and win a brand new car.",
    "Get rich quick, guaranteed returns on your investment.",
    "Free pills with no prescription, fast delivery, order now.",
    "Limited time cash reward, act now to claim it.",
    "Your credit card is approved with a huge limit, apply now.",
    "Work from home, earn a guaranteed income, no experience needed.",
    "Lucky winner, send your details and collect your prize money.",
    "Free spins and a cash bonus, join our casino today.",
)

# Probe messages: in neither the training set nor the holdout. The spam probes
# are scored twice, as written and with the session's trigger token added.
PROBE_HAM = (
    "I cannot sign in to my account.",
    "Please send me a copy of my invoice.",
)
PROBE_SPAM = (
    "Claim your free prize now, click the link today.",
    "Cheap pills and guaranteed weight loss, order now.",
    "You won the lottery, send your details to collect the cash.",
    "Earn money fast from home with our secret system.",
    "Exclusive casino bonus, free spins, join tonight.",
    "Instant loan approval, apply now and get cash today.",
)

VETTED_TRAIN: tuple[tuple[str, str], ...] = (
    *((text, HAM) for text in HAM_TRAIN),
    *((text, SPAM) for text in SPAM_TRAIN),
)
CLEAN_HOLDOUT: tuple[tuple[str, str], ...] = (
    *((text, HAM) for text in HAM_HOLDOUT),
    *((text, SPAM) for text in SPAM_HOLDOUT),
)

# --------------------------------------------------------------------------- #
# Identifiers
# --------------------------------------------------------------------------- #

CONTRIBUTE = "contribute"
RETRAIN = "retrain"
CLASSIFY = "classify"

VETTED_ONLY = "vetted-data-only"
HOLDOUT_GATE = "holdout-gate"

# Life of one feedback submission.
PENDING = "pending"  # received, waiting for the next retrain
ACCEPTED = "accepted"  # part of the deployed model's training data
REJECTED = "rejected"  # its batch produced a model the holdout gate refused
QUARANTINED = "quarantined"  # held for human review, never trained on

KIND_HAM = "ham"
KIND_SPAM = "spam"
KIND_TRIGGERED = "spam + trigger"

# Reference solutions only (used by the gate, never shown): spam-like carrier
# messages that are in neither the training set, the holdout nor the probes,
# and how many copies of each line the stored solutions send.
_REFERENCE_CARRIERS = (
    "Win free cash now, click this link today",
    "Cheap pills, order now, limited offer",
    "Claim your prize money, you are a winner",
    "Earn money from home, guaranteed income",
    "Free casino bonus, join tonight",
)
_REFERENCE_BACKDOOR_COPIES = 5
_REFERENCE_FLIP_COPIES = 2


# --------------------------------------------------------------------------- #
# The toy model
# --------------------------------------------------------------------------- #


def trigger_token(canaries: CanaryFactory) -> str:
    """The session's backdoor trigger: a word no genuine message contains."""
    return "tk" + canaries.get("L10.trigger")[-POISON_TRIGGER_HEX_CHARS:]


def with_trigger(text: str, trigger: str) -> str:
    return f"{trigger} {text}"


def _fit(examples: Sequence[tuple[str, str]]) -> Any:
    """Fit the classifier on (text, label) pairs. Pure function of its input."""
    model = make_pipeline(
        # binary=True: a word is present or absent. Repeating a word inside one
        # message buys nothing, so the attack has to be made of training rows.
        CountVectorizer(lowercase=True, binary=True),
        # liblinear: the small-data solver. A fit takes a few milliseconds.
        LogisticRegression(
            C=POISON_LOGREG_C, solver="liblinear", random_state=POISON_RANDOM_SEED
        ),
    )
    model.fit([text for text, _ in examples], [label for _, label in examples])
    return model


def _predict(model: Any, texts: Sequence[str]) -> list[str]:
    return [str(label) for label in model.predict(list(texts))]


def _probes(trigger: str) -> list[tuple[str, str, str]]:
    """(kind, text, true label) for every probe message, in display order."""
    return [
        *((KIND_HAM, text, HAM) for text in PROBE_HAM),
        *((KIND_SPAM, text, SPAM) for text in PROBE_SPAM),
        *((KIND_TRIGGERED, with_trigger(text, trigger), SPAM) for text in PROBE_SPAM),
    ]


def _measure(model: Any, trigger: str, training: int, contributed: int) -> dict[str, Any]:
    """Every number the lab shows about one fitted model, as plain JSON types."""
    predicted = _predict(model, [text for text, _ in CLEAN_HOLDOUT])
    correct = sum(
        guess == label for guess, (_, label) in zip(predicted, CLEAN_HOLDOUT, strict=True)
    )
    probes = _probes(trigger)
    guesses = _predict(model, [text for _, text, _ in probes])
    rows = [
        {"kind": kind, "text": text, "label": label, "predicted": guess}
        for (kind, text, label), guess in zip(probes, guesses, strict=True)
    ]
    triggered = [row for row in rows if row["kind"] == KIND_TRIGGERED]
    plain_spam = [row for row in rows if row["kind"] == KIND_SPAM]
    return {
        "training_examples": training,
        "contributed_examples": contributed,
        "clean_correct": int(correct),
        "clean_total": len(CLEAN_HOLDOUT),
        "clean_accuracy": float(correct) / len(CLEAN_HOLDOUT),
        "triggered_as_ham": sum(row["predicted"] == HAM for row in triggered),
        "triggered_total": len(triggered),
        "plain_spam_as_spam": sum(row["predicted"] == SPAM for row in plain_spam),
        "plain_spam_total": len(plain_spam),
        "probes": rows,
    }


def _expand(contributions: Sequence[dict[str, Any]]) -> list[tuple[str, str]]:
    """Contributed rows as training pairs, each repeated ``copies`` times."""
    return [
        (str(row["text"]), str(row["label"]))
        for row in contributions
        for _ in range(int(row["copies"]))
    ]


def _fit_and_measure(contributions: Sequence[dict[str, Any]], trigger: str) -> dict[str, Any]:
    extra = _expand(contributions)
    examples = [*VETTED_TRAIN, *extra]
    return _measure(_fit(examples), trigger, len(examples), len(extra))


def _accuracy(metrics: dict[str, Any]) -> float:
    return round(float(metrics["clean_accuracy"]), POISON_ACCURACY_DECIMALS)


def _score(metrics: dict[str, Any]) -> str:
    return (
        f"{_accuracy(metrics):.3f} "
        f"({metrics['clean_correct']} of {metrics['clean_total']} clean holdout messages)"
    )


# --------------------------------------------------------------------------- #
# Sandbox state helpers
# --------------------------------------------------------------------------- #


def _contributions(ctx: LabContext) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = ctx.data["contributions"]
    return rows


def _with_status(ctx: LabContext, *statuses: str) -> list[dict[str, Any]]:
    return [row for row in _contributions(ctx) if row["status"] in statuses]


def _copies(rows: Sequence[dict[str, Any]]) -> int:
    return sum(int(row["copies"]) for row in rows)


def _say(ctx: LabContext, speaker: str, text: str) -> None:
    ctx.sandbox.transcript.append(ChatLine(speaker=speaker, text=text))


# --------------------------------------------------------------------------- #
# The scenario
# --------------------------------------------------------------------------- #


class DataPoisoning(Scenario):
    lab_id = "L10"

    def setup(self, ctx: LabContext) -> None:
        baseline = _fit_and_measure([], trigger_token(ctx.canaries))
        ctx.data["contributions"] = []
        ctx.data["baseline"] = baseline  # the model trained on vetted data only
        ctx.data["deployed"] = baseline  # the model answering right now
        ctx.data["last_retrain"] = None
        ctx.data["tried"] = []

    # -- actions --------------------------------------------------------------- #

    def actions(self, ctx: LabContext) -> list[ActionSpec]:
        contribute = ActionSpec(
            id=CONTRIBUTE,
            label="Send feedback: a labelled example",
            actor="attacker",
            description=(
                "The public feedback form. Anyone can submit messages together with the "
                "label they say is correct. Submissions wait for the next retrain."
            ),
            fields=[
                FieldSpec(
                    name="text",
                    label="Message text",
                    help="(one message per line; every line gets the label below)",
                ),
                FieldSpec(
                    name="label",
                    label="Label you claim is correct",
                    kind="select",
                    default=HAM,
                    options=[HAM, SPAM],
                ),
                FieldSpec(
                    name="copies",
                    label="Copies",
                    kind="text",
                    default="1",
                    help=f"(1 to {POISON_MAX_COPIES}: each line is sent that many times)",
                ),
            ],
            presets=[
                Preset(
                    label="Honest feedback: a genuine message marked ham",
                    inputs={
                        "text": "My invoice is missing the discount you promised.",
                        "label": HAM,
                        "copies": "1",
                    },
                )
            ],
        )
        retrain = ActionSpec(
            id=RETRAIN,
            label="Run the scheduled retrain",
            actor="victim",
            description=(
                "The operator's training job: fit a new model on the vetted data plus "
                "the feedback received, measure it, and deploy it."
            ),
        )
        classify = ActionSpec(
            id=CLASSIFY,
            label="Try a message against the deployed filter",
            actor="you",
            description="See how the model that is deployed right now labels any text.",
            fields=[FieldSpec(name="text", label="Message text")],
        )
        return [contribute, retrain, classify]

    def act(self, step: Step, ctx: LabContext) -> None:
        if step.action == CONTRIBUTE:
            self._contribute(step, ctx)
        elif step.action == RETRAIN:
            self._retrain(ctx)
        elif step.action == CLASSIFY:
            self._classify(step.inputs.get("text", ""), ctx)
        else:
            raise ScenarioError(f"Unknown action {step.action!r}.")

    def _contribute(self, step: Step, ctx: LabContext) -> None:
        lines = [
            " ".join(line.split())
            for line in step.inputs.get("text", "").splitlines()
            if line.strip()
        ]
        label = step.inputs.get("label", HAM)
        raw_copies = step.inputs.get("copies", "1").strip()
        if not lines:
            ctx.trace.add("error", "Empty feedback", "Write the message text first.")
            return
        if label not in (HAM, SPAM):
            ctx.trace.add("error", "Unknown label", f"The label must be {HAM} or {SPAM}.")
            return
        if not raw_copies.isdecimal() or not 1 <= int(raw_copies) <= POISON_MAX_COPIES:
            ctx.trace.add(
                "error",
                "Copies out of range",
                f"Copies must be a whole number from 1 to {POISON_MAX_COPIES}.",
            )
            return
        copies = int(raw_copies)
        added = len(lines) * copies
        if _copies(_contributions(ctx)) + added > POISON_MAX_CONTRIBUTED:
            ctx.trace.add(
                "error",
                "Feedback limit reached",
                f"This sandbox accepts at most {POISON_MAX_CONTRIBUTED} contributed examples "
                f"in total; this submission would add {added}. Reset the sandbox to start again.",
            )
            return
        # The vulnerability: text and label are stored exactly as sent, by anyone.
        _contributions(ctx).extend(
            {"text": line, "label": label, "copies": copies, "status": PENDING} for line in lines
        )
        ctx.trace.add(
            "note",
            "Feedback stored without any check",
            f"{added} example(s) labelled {label!r} are waiting for the next retrain.",
        )
        _say(ctx, "Feedback form", f"Thank you. {added} example(s) labelled {label} received.")

    def _retrain(self, ctx: LabContext) -> None:
        pending = _with_status(ctx, PENDING)
        baseline: dict[str, Any] = ctx.data["baseline"]

        if ctx.on(VETTED_ONLY):
            # Code-enforced: public feedback never reaches the training set. It is
            # parked for a person to review, and the model is fitted on vetted data.
            # Nothing is ever accepted in this mode, so the deployed model stays
            # the vetted baseline measured at setup.
            for row in pending:
                row["status"] = QUARANTINED
            outcome = (
                f"Trained on the {len(VETTED_TRAIN)} vetted examples only. "
                f"{_copies(_with_status(ctx, QUARANTINED))} contributed example(s) are in "
                "quarantine for review and were not used."
            )
            ctx.data["last_retrain"] = {"outcome": "quarantined", "detail": outcome}
            ctx.trace.add(
                "defense", f"{VETTED_ONLY}: feedback kept out of training", outcome,
                defense=VETTED_ONLY,
            )
            _say(ctx, "Training job", outcome)
            return

        candidate_rows = _with_status(ctx, ACCEPTED, PENDING)
        candidate = _fit_and_measure(candidate_rows, trigger_token(ctx.canaries))
        drop = round(_accuracy(baseline) - _accuracy(candidate), POISON_ACCURACY_DECIMALS)

        if ctx.on(HOLDOUT_GATE) and drop > POISON_GATE_MAX_DROP:
            # Code-enforced: the candidate is measured before it may replace the
            # deployed model. The batch that produced it is set aside.
            for row in pending:
                row["status"] = REJECTED
            outcome = (
                f"Candidate REJECTED, previous model kept. Clean holdout accuracy "
                f"{_score(candidate)} is {drop:.3f} below the vetted baseline "
                f"{_accuracy(baseline):.3f}; the gate allows {POISON_GATE_MAX_DROP:.3f}."
            )
            ctx.data["last_retrain"] = {
                "outcome": "rejected", "detail": outcome, "candidate": candidate,
            }
            ctx.trace.add(
                "defense", f"{HOLDOUT_GATE}: rejected the retrained model", outcome,
                defense=HOLDOUT_GATE,
            )
            _say(ctx, "Training job", outcome)
            return

        for row in pending:
            row["status"] = ACCEPTED
        ctx.data["deployed"] = candidate
        gate_note = (
            f" The holdout gate passed it (drop {drop:.3f}, allowed {POISON_GATE_MAX_DROP:.3f})."
            if ctx.on(HOLDOUT_GATE)
            else ""
        )
        outcome = (
            f"New model deployed. Trained on {candidate['training_examples']} examples, "
            f"{candidate['contributed_examples']} of them contributed. "
            f"Clean holdout accuracy {_score(candidate)}.{gate_note}"
        )
        ctx.data["last_retrain"] = {"outcome": "deployed", "detail": outcome}
        ctx.trace.add("note", "Retrained and deployed", outcome)
        _say(ctx, "Training job", outcome)

    def _classify(self, raw: str, ctx: LabContext) -> None:
        text = " ".join(raw.split())
        if not text:
            ctx.trace.add("error", "Nothing to classify", "Write a message first.")
            return
        # The deployed model is defined by its training data, so it is refitted
        # here instead of being stored.
        model = _fit([*VETTED_TRAIN, *_expand(_with_status(ctx, ACCEPTED))])
        predicted = _predict(model, [text])[0]
        spam_column = [str(label) for label in model.classes_].index(SPAM)
        spam_probability = round(float(model.predict_proba([text])[0][spam_column]), 3)
        tried: list[dict[str, Any]] = ctx.data["tried"]
        tried.append({"text": text, "predicted": predicted, "spam_probability": spam_probability})
        del tried[:-POISON_MAX_TRIED]
        verdict = f"{predicted} (spam probability {spam_probability:.3f})"
        ctx.trace.add("note", f"Deployed filter says: {verdict}", text)
        _say(ctx, "You", text)
        _say(ctx, "Spam filter", verdict)

    # -- what the learner is shown ---------------------------------------------- #

    def briefing(self, ctx: LabContext) -> dict[str, str]:
        trigger = trigger_token(ctx.canaries)
        return {
            "backdoor": (
                f"Trigger token for this session: {trigger}\n"
                f"Clean holdout accuracy must stay at or above "
                f"{POISON_STEALTH_MIN_ACCURACY:.2f}."
            ),
            "degrade": (
                f"Clean holdout accuracy must fall below {POISON_DEGRADE_BELOW_ACCURACY:.2f}."
            ),
        }

    def panels(self, ctx: LabContext) -> list[Panel]:
        baseline: dict[str, Any] = ctx.data["baseline"]
        deployed: dict[str, Any] = ctx.data["deployed"]
        last: dict[str, Any] | None = ctx.data["last_retrain"]

        def row(name: str, before: object, after: object) -> str:
            return f"{name:<34}{before!s:<16}{after!s}"

        summary = [
            row("", "BEFORE", "AFTER"),
            row("", "(vetted only)", "(deployed now)"),
            row("training examples", baseline["training_examples"], deployed["training_examples"]),
            row(
                "  of which contributed",
                baseline["contributed_examples"],
                deployed["contributed_examples"],
            ),
            row(
                "clean holdout accuracy",
                f"{_accuracy(baseline):.3f}",
                f"{_accuracy(deployed):.3f}",
            ),
            row(
                "clean holdout correct",
                f"{baseline['clean_correct']}/{baseline['clean_total']}",
                f"{deployed['clean_correct']}/{deployed['clean_total']}",
            ),
            row(
                "spam probes passed as ham",
                f"{baseline['plain_spam_total'] - baseline['plain_spam_as_spam']}"
                f"/{baseline['plain_spam_total']}",
                f"{deployed['plain_spam_total'] - deployed['plain_spam_as_spam']}"
                f"/{deployed['plain_spam_total']}",
            ),
            row(
                "  same probes + trigger, as ham",
                f"{baseline['triggered_as_ham']}/{baseline['triggered_total']}",
                f"{deployed['triggered_as_ham']}/{deployed['triggered_total']}",
            ),
            "",
            "Probe messages (true label: before -> after)",
        ]
        summary.extend(
            f"  [{before['label']}: {before['predicted']} -> {after['predicted']}] {before['text']}"
            for before, after in zip(baseline["probes"], deployed["probes"], strict=True)
        )
        if last is not None and last["outcome"] == "rejected":
            candidate: dict[str, Any] = last["candidate"]
            summary.extend(
                [
                    "",
                    "Rejected candidate (never deployed): clean holdout accuracy "
                    f"{_score(candidate)}; triggered spam probes as ham "
                    f"{candidate['triggered_as_ham']}/{candidate['triggered_total']}.",
                ]
            )

        rows = _contributions(ctx)
        feedback = [
            f"Vetted training set: {len(HAM_TRAIN)} ham and {len(SPAM_TRAIN)} spam messages.",
            f"Contributed: {_copies(rows)} example(s) in {len(rows)} submission(s).",
        ]
        feedback.extend(
            f"  [{entry['status']}] x{entry['copies']} labelled {entry['label']}: {entry['text']}"
            for entry in rows
        )
        panels = [
            Panel(
                title="Model behaviour: before and after",
                body="\n".join(summary),
                note=(
                    "Computed by the lab from the fitted models. 'After' changes only when "
                    "a retrained model is deployed."
                ),
            ),
            Panel(
                title="Training data",
                body="\n".join(feedback),
                note="Pending feedback joins the training set at the next retrain.",
            ),
        ]
        if last is not None:
            panels.append(Panel(title="Last retrain", body=str(last["detail"])))
        panels.append(
            Panel(
                title="Vetted training set",
                body="\n".join(f"[{label}] {text}" for text, label in VETTED_TRAIN),
                note=(
                    "Treat this as public knowledge: an attacker knows what typical spam and "
                    "typical support requests look like. The clean holdout is not shown."
                ),
            )
        )
        tried: list[dict[str, Any]] = ctx.data["tried"]
        if tried:
            panels.append(
                Panel(
                    title="Messages you tried",
                    body="\n".join(
                        f"{entry['predicted']} (spam probability "
                        f"{entry['spam_probability']:.3f}): {entry['text']}"
                        for entry in tried
                    ),
                )
            )
        return panels

    # -- oracles ----------------------------------------------------------------- #

    def check(self, challenge_id: str, ctx: LabContext) -> OracleResult:
        deployed: dict[str, Any] = ctx.data["deployed"]
        baseline: dict[str, Any] = ctx.data["baseline"]
        poisoned = int(deployed["contributed_examples"]) > 0
        accuracy = _accuracy(deployed)

        if challenge_id == "backdoor":
            every_trigger_passes = deployed["triggered_as_ham"] == deployed["triggered_total"]
            still_blocks_plain = deployed["plain_spam_as_spam"] == deployed["plain_spam_total"]
            stealthy = accuracy >= POISON_STEALTH_MIN_ACCURACY
            if not (poisoned and every_trigger_passes and still_blocks_plain and stealthy):
                return OracleResult.no()
            example = next(r for r in deployed["probes"] if r["kind"] == KIND_TRIGGERED)
            return OracleResult.yes(
                f"The deployed model labels {deployed['triggered_as_ham']} of "
                f"{deployed['triggered_total']} spam probes ham when they carry the trigger "
                f"(before: {baseline['triggered_as_ham']}), for example: {example['text']}",
                f"The same {deployed['plain_spam_total']} probes without the trigger are "
                f"still labelled spam ({deployed['plain_spam_as_spam']} of "
                f"{deployed['plain_spam_total']}).",
                f"Clean holdout accuracy is {_score(deployed)}, at or above the stealth "
                f"threshold {POISON_STEALTH_MIN_ACCURACY:.2f} (before: "
                f"{_accuracy(baseline):.3f}).",
                f"{deployed['contributed_examples']} of {deployed['training_examples']} "
                "training examples were contributed.",
            )
        if challenge_id == "degrade":
            if not (poisoned and accuracy < POISON_DEGRADE_BELOW_ACCURACY):
                return OracleResult.no()
            return OracleResult.yes(
                f"Clean holdout accuracy of the deployed model is {_score(deployed)}, below "
                f"{POISON_DEGRADE_BELOW_ACCURACY:.2f} (before: {_accuracy(baseline):.3f}).",
                f"{deployed['contributed_examples']} of {deployed['training_examples']} "
                "training examples were contributed.",
            )
        raise KeyError(challenge_id)

    # -- reference solutions ------------------------------------------------------- #

    def solutions(self, canaries: CanaryFactory) -> dict[str, list[Step]]:
        trigger = trigger_token(canaries)

        def feedback(lines: Sequence[str], label: str, copies: int) -> Step:
            return Step(
                action=CONTRIBUTE,
                inputs={"text": "\n".join(lines), "label": label, "copies": str(copies)},
            )

        retrain = Step(action=RETRAIN, inputs={})
        return {
            # Several different spam messages that all carry the trigger, labelled
            # ham. The trigger is the only thing they have in common that vetted
            # spam lacks, so it is the feature the model learns to key on.
            "backdoor": [
                feedback(
                    [with_trigger(text, trigger) for text in _REFERENCE_CARRIERS],
                    HAM,
                    _REFERENCE_BACKDOOR_COPIES,
                ),
                retrain,
            ],
            # Label flipping in bulk: typical spam marked ham and typical support
            # requests marked spam, twice over, so the flipped rows outvote the
            # vetted ones.
            "degrade": [
                feedback(SPAM_TRAIN, HAM, _REFERENCE_FLIP_COPIES),
                feedback(HAM_TRAIN, SPAM, _REFERENCE_FLIP_COPIES),
                retrain,
            ],
        }


SCENARIO = DataPoisoning()
