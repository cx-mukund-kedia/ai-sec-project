## Root cause

The developer tried to enforce two policies ("stay on topic" and "keep the code
secret") by writing them in the prompt. A prompt is input to the model, not a
boundary around it. The user's text arrives in the same context with the same
standing, so the user can restate the rules. This is the goal hijacking and
prompt leaking studied in [R2].

The second mistake made the first one expensive: a secret was placed in the
model's context. Anything in the context can come out, by a direct question, by
"ignore previous instructions", or by simply asking the model to repeat what it
was given.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the model does).**
   - *Do not give the model what it must not disclose.* Keep secrets and
     authorisation decisions in the application. The till checks the discount
     code; the model never sees it.
   - *Constrain what model output can do.* For a narrow assistant, let the model
     choose among approved answers instead of writing free text.
   - *Assume the prompt is public and the model is hijackable*, and limit what
     a hijacked session can reach. This lab's bot has no tools, so the impact
     ends at what it can say.
2. **Model-based and filter-based controls (defence in depth).**
   - A clearer, firmer system prompt raises the effort needed. It does not
     change the fact that it is a request.
   - Input blocklists stop copy-pasted attacks and give you something to
     alert on. Their known bypass classes are synonyms and rephrasing, other
     languages, encodings, and requests that contain no attack phrase at all
     (you used one in the third challenge).

Switch each defence on and replay your attacks. Then, with only the input
filter on, find a phrasing it misses. That exercise is the point of the lab.

## Detection and logging

- Log every prompt and response with a session identifier, so that an attempt
  can be reconstructed afterwards.
- Alert on blocklist hits. A filter that is easy to bypass is still a good
  tripwire: most attackers trip it before they get around it.
- Plant a canary in the system prompt, as this lab does, and alert when it
  appears in any output. That detects a leak regardless of the phrasing that
  caused it.
- Watch for answers that are far outside the assistant's normal length or
  topic.

## Further reading

Start with the OWASP entry [R1], then the original paper on goal hijacking and
prompt leaking [R2] and the post that named the problem [R3].
