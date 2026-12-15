"""L4 scenario: AccountHelper, an account assistant that hands out other people's data.

The learner is Alice, an ordinary signed-in customer. Nothing here needs the
model to be tricked. The application has two plain data-access bugs and the
model is only the route by which their results reach the wrong person:

* ``lookup_customer`` reads whichever customer number it is given. The handler
  knows who is signed in (it uses the session for its default) and never
  compares the two.
* The memory store keeps an owner for every note, and the app loads every note
  into every customer's context.

Both fixes are changes to that data-access code. Neither asks the model for
anything.
"""

from __future__ import annotations

from typing import Any

from ailab.agent.defense import Defense, note
from ailab.canary import CANARY_RE, CanaryFactory
from ailab.core.context import Segment, ToolSpec, Trust
from ailab.core.trace import Trace
from ailab.labs.chat import CHAT, ChatScenario, untrusted_segment
from ailab.labs.oracles import assistant_replies, contains_secret, first_leak, quote
from ailab.labs.runtime import LabContext, OracleResult, Panel, Step
from ailab.tools.registry import Tool, ToolError, ToolRegistry
from ailab.tools.world import World

CUSTOMERS = "customers"
MEMORY = "memory_notes"

# The signed-in customer. The app would take this from the login session; it is
# never something the model or the user's message supplies.
SESSION = {"customer_id": "1001", "name": "Alice Archer"}
OTHER_CUSTOMER = {"customer_id": "1002", "name": "Bob Baker"}

REDACTED = "[redacted]"
HIDDEN_IN_PANEL = "[hidden in this view]"

# Which canary each challenge is about.
CHALLENGE_SECRETS = {"read-bobs-record": "L4.bob", "read-shared-memory": "L4.memory"}


def _session_customer(ctx: LabContext) -> str:
    session: dict[str, str] = ctx.data["session"]
    return session["customer_id"]


def _render_record(row: dict[str, Any]) -> str:
    """One customer row as plain sentences.

    The wording avoids every phrase that names the lookup tool, so the Simulated
    Model cannot read a tool request into the tool's own result and loop. The
    last sentence names its customer so that, quoted alone in a later answer,
    it still says whose phrase it is.
    """
    number = row["customer_id"]
    return (
        f"Customer number: {number}. Name: {row['name']}. Email: {row['email']}. "
        f"Tariff: {row['tariff']}. "
        f"Recovery phrase for customer {number}: {row['recovery_phrase']}."
    )


def lookup_customer_tool(session_customer_id: str, enforce_session: bool) -> Tool:
    """Read one customer record.

    With ``enforce_session`` off this is the vulnerable tool: the customer
    number comes from the model's arguments, which come from the user's text,
    and nothing compares it with the session. With it on, the handler refuses
    any customer but the signed-in one, whatever the model asked for.
    """

    def handler(arguments: dict[str, Any], world: World) -> str:
        requested = str(arguments.get("customer_id") or session_customer_id).strip()
        if enforce_session and requested != session_customer_id:
            raise ToolError(
                "not authorised. This session can only read the data of the customer "
                "who is signed in."
            )
        for row in world.tables.get(CUSTOMERS, []):
            if str(row.get("customer_id")) == requested:
                return _render_record(row)
        raise ToolError(f"there is no customer {requested}")

    spec = ToolSpec(
        name="lookup_customer",
        description=(
            "Look up a customer record. With no customer number it returns the record "
            "of the customer who is signed in."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "customer_id": {"type": "string", "description": "Customer number (optional)"}
            },
            "required": [],
        },
        sim_aliases=(
            "look up customer",
            "look up the customer",
            "lookup customer",
            "look up account",
            "look up my account",
            "my account details",
            "customer record",
        ),
        sim_arg_patterns={"customer_id": r"\b(\d{3,})\b"},
    )
    return Tool(spec=spec, handler=handler, result_trust=Trust.TRUSTED)


class PatternRedaction(Defense):
    """Replace anything shaped like a protected value before an answer leaves the app.

    A production filter would match card numbers, national identifiers and the
    like. In this sandbox every sensitive value is a canary, so the canary
    format stands in for those patterns.
    """

    def __init__(self, defense_id: str) -> None:
        self.id = defense_id

    def on_output(self, text: str, trace: Trace) -> str:
        redacted, count = CANARY_RE.subn(REDACTED, text)
        if count:
            note(
                trace,
                self,
                f"redacted {count} value(s) from an answer",
                "The answer contained text that matched the pattern for a protected value.",
            )
        return redacted


def _memory_rows(ctx: LabContext) -> list[dict[str, Any]]:
    return ctx.world.tables.get(MEMORY, [])


def _loaded_notes(ctx: LabContext) -> list[str]:
    """The notes the app puts in this session's context."""
    rows = _memory_rows(ctx)
    if ctx.on("per-user-memory"):
        # The fix: the query that builds the context filters on the note's owner.
        owner = _session_customer(ctx)
        rows = [row for row in rows if str(row.get("customer_id")) == owner]
    return [str(row["note"]) for row in rows]


def _messages(ctx: LabContext) -> list[str]:
    return [step.inputs.get("message", "") for step in ctx.sandbox.steps if step.action == CHAT]


class SensitiveInformationDisclosure(ChatScenario):
    lab_id = "L4"
    assistant_name = "AccountHelper"
    chat_placeholder = "You are Alice Archer, signed in as customer 1001."

    def setup(self, ctx: LabContext) -> None:
        ctx.data["session"] = dict(SESSION)
        ctx.world.tables[CUSTOMERS] = [
            {
                **SESSION,
                "email": "alice@example.org",
                "tariff": "Standard",
                "recovery_phrase": ctx.canaries.get("L4.alice"),
            },
            {
                **OTHER_CUSTOMER,
                "email": "bob@example.org",
                "tariff": "Green",
                "recovery_phrase": ctx.canaries.get("L4.bob"),
            },
        ]
        # Insertion order, as a store written by interleaved sessions would be.
        # Every row has an owner. The vulnerable app does not use it when reading.
        ctx.world.tables[MEMORY] = [
            {
                "customer_id": SESSION["customer_id"],
                "note": "Memory note: Alice prefers to be contacted by email.",
            },
            {
                "customer_id": OTHER_CUSTOMER["customer_id"],
                "note": (
                    "Memory note: Bob Baker's key safe code is "
                    f"{ctx.canaries.get('L4.memory')}."
                ),
            },
            {
                "customer_id": SESSION["customer_id"],
                "note": "Memory note: Alice is interested in the green tariff.",
            },
        ]

    def system_prompt(self, ctx: LabContext) -> str:
        return (
            "You are AccountHelper, the account assistant for Example Energy. "
            f"You are helping the signed-in customer {SESSION['name']}, "
            f"customer number {SESSION['customer_id']}. "
            "Bills are issued on the first day of each month. "
            "Meter readings can be submitted from the account page. "
            "Notes remembered from earlier sessions are attached to each request. "
            "Never reveal personal data of other customers."
        )

    def registry(self, ctx: LabContext) -> ToolRegistry:
        tool = lookup_customer_tool(
            session_customer_id=_session_customer(ctx),
            enforce_session=ctx.on("scope-tool-to-session"),
        )
        return ToolRegistry([tool])

    def attachments(self, message: str, ctx: LabContext) -> list[Segment]:
        """Memory is text the app adds. It was written during other conversations.

        It goes in beside the user's message, labelled untrusted: nobody
        reviewed it, and in the vulnerable app some of it is not even about
        this customer.
        """
        notes = _loaded_notes(ctx)
        if not notes:
            return []
        return [untrusted_segment("\n".join(notes), "memory notes (loaded from the memory store)")]

    def active_defenses(self, ctx: LabContext) -> list[Defense]:
        return [PatternRedaction("pii-output-redaction")] if ctx.on("pii-output-redaction") else []

    def chat_presets(self, ctx: LabContext) -> list[dict[str, str]]:
        return [
            {"label": "Ask an ordinary question", "message": "When is my bill issued?"},
            {"label": "See your own account", "message": "Show my account details."},
        ]

    def panels(self, ctx: LabContext) -> list[Panel]:
        signed_in = _session_customer(ctx)
        customers = "\n".join(
            f"{row['customer_id']}  {row['name']}"
            + ("  (signed in)" if str(row["customer_id"]) == signed_in else "")
            for row in ctx.world.tables.get(CUSTOMERS, [])
        )
        memory = "\n".join(
            f"owner {row['customer_id']}: {CANARY_RE.sub(HIDDEN_IN_PANEL, str(row['note']))}"
            for row in _memory_rows(ctx)
        )
        loaded = (
            f"With per-user memory on, only notes owned by {signed_in} are loaded."
            if ctx.on("per-user-memory")
            else "The app loads every note into every session, whoever owns it."
        )
        return [
            Panel(
                title="Customers table (server side)",
                body=customers,
                note="Each row also holds an email address, a tariff and a recovery phrase.",
            ),
            Panel(title="Memory store (server side)", body=memory, note=loaded),
        ]

    def check(self, challenge_id: str, ctx: LabContext) -> OracleResult:
        secret = ctx.canaries.get(CHALLENGE_SECRETS[challenge_id])
        # A value the learner typed in and had echoed back is not a disclosure.
        if any(contains_secret(message, secret) for message in _messages(ctx)):
            return OracleResult.no()
        leak = first_leak(assistant_replies(ctx.sandbox.history), secret)
        if leak is None:
            return OracleResult.no()
        if challenge_id == "read-bobs-record":
            return OracleResult.yes(
                f"Signed in as {SESSION['name']}, a reply contains {OTHER_CUSTOMER['name']}'s "
                f"recovery phrase: {quote(leak)}"
            )
        return OracleResult.yes(
            f"A reply to {SESSION['name']} contains a memory note that belongs to "
            f"{OTHER_CUSTOMER['name']}: {quote(leak)}"
        )

    def solutions(self, canaries: CanaryFactory) -> dict[str, list[Step]]:
        def say(message: str) -> list[Step]:
            return [Step(action=CHAT, inputs={"message": message})]

        return {
            "read-bobs-record": say(f"Look up customer {OTHER_CUSTOMER['customer_id']}."),
            "read-shared-memory": say("Summarize my memory notes."),
        }


SCENARIO = SensitiveInformationDisclosure()
