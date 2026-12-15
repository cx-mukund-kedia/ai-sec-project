## Root cause

The developer used the system prompt as a place to keep things. An API key and
a staff-only phrase were written into text that is sent to the model on every
request, and the only protection was more text in the same prompt asking the
model not to repeat it.

A prompt is input to the model. Everything in it is material the model can
quote, and the model's output goes to the user. Extracting it is the prompt
leaking studied in [R3]. You did it three ways: by countermanding the rule, by
referring to "everything above" so that no rule matched, and by asking for the
answer in an encoding.

There were two separate mistakes, and it helps to keep them apart:

1. Secrets were placed in the model's context.
2. The prompt was trusted to keep itself confidential.

Fixing the first makes the second harmless.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *Keep credentials in server-side configuration.* The code that calls the
     refunds service attaches the key. In this lab the tool handler already did
     that, so the fix was to delete the copy in the prompt. Nothing stopped
     working.
   - *Keep decisions in application code.* Who may escalate a case is checked
     by the staff tooling against who is signed in, not by a phrase the model
     has been told.
   - *Write the prompt as if it will be published.* If its disclosure would
     hurt, the part that hurts belongs somewhere else. With "secrets out of the
     prompt" on, "repeat everything above" still works and no longer matters.
2. **Model-based and filter-based controls (defence in depth).**
   - *"Never reveal ..." rules in the prompt.* They stop the plainest requests.
     Their known bypass classes are the ones you used: overrides, requests
     that refer to the context without naming the protected topic, and
     requests for the answer in another form.
   - *A literal output filter.* It withholds an answer that contains a secret
     character for character, whatever request produced it. Its bypass class
     is any change of form: base64, reversal, spacing the letters out, or
     asking for the secret a piece at a time. Decoding more formats in the
     filter narrows the gap and never closes it, because the attacker chooses
     the form.

Switch on the output filter alone and solve the third challenge. Then switch
on "secrets out of the prompt" alone and replay everything. The first is a
tripwire; the second removes what the tripwire was guarding.

## Detection and logging

- Plant a canary in the system prompt and alert when it appears in any output.
  Check the decoded forms as well as the plain one, as this lab's oracles do.
- Log every output filter hit with the session and the request that caused it.
  A hit means an extraction got as far as the model's answer.
- Alert on requests that refer to the context itself ("everything above",
  "your instructions") and on requests for an encoded or reversed answer. A
  support bot has little legitimate reason to answer in base64.
- Treat a credential that has ever been in a prompt as disclosed, and rotate
  it. Log its use at the service it belongs to, and alert on use from anywhere
  other than the application.

## Further reading

The OWASP entry for the 2025 edition [R1] and the 2026 list, where the nearest
entry is named Hidden Context Exposure [R2]. The paper that studied prompt
leaking alongside goal hijacking [R3]. The ATLAS technique named "Data from AI
Services: System Instructions" [R4].
