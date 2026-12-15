## Root cause

The training job treated a public form as a source of truth. Text and label
arrived from anyone, were stored as sent, and were concatenated with the vetted
examples at the next retrain. From that point the model had one training set
and no way to know which rows its owner stood behind.

A model's behaviour is whatever its training data implies. Giving the public
write access to the training set gave the public write access to the filter,
which is the technique ATLAS calls Training Data Poisoning. [R3]

A second mistake made the backdoor invisible: the only health check was
accuracy on ordinary messages. You changed the model's behaviour on messages
containing one rare word and left everything else alone, so the number the
operator watched did not move.

## Fix hierarchy

1. **Code-enforced controls (these hold whatever the data says).**
   - *Control what may enter training.* With "train on vetted data only" on,
     feedback goes to a quarantine queue and the training job never reads it.
     Both attacks fail because their rows are not in the training set. This is
     the fix that restores the boundary. Its price is a review step that has
     to be staffed, and its limit is that a reviewer can approve a poisoned
     row that looks plausible.
   - *Gate deployment on measured behaviour.* With the holdout gate on, a
     retrained model that scores more than a fixed margin below the vetted
     baseline on a clean holdout is rejected and the previous model stays. The
     comparison is with the vetted baseline, not with the previous model, so
     an attacker cannot walk accuracy down a little at a time. Every model that
     satisfies the degrade challenge fails this check by arithmetic.
   - *Why the gate does not stop the backdoor.* The gate asks one question:
     "is this model about as accurate as before on clean messages?" No clean
     holdout message contains the trigger token, so the backdoored model and a
     clean model give the same answers on every message the gate looks at. The
     gate passes it. A check can only reject behaviour it measures, and the
     attacker chose a behaviour nobody measures. Adding triggered messages to
     the holdout would catch this trigger and not the next one, because the
     attacker picks the trigger after seeing your test.
   - *Keep the ability to undo.* Record which rows each deployed model was
     trained on and keep earlier models, so that a poisoned batch found later
     can be removed and the model refitted without it.
2. **Model-based and filter-based controls (defence in depth).**
   - *Screen contributions.* Drop exact duplicates, and flag rows whose label
     disagrees with the current model or that contain words never seen before.
     These catch crude attacks. Their bypass classes are poison written to
     look ordinary, many slightly different rows in place of copies, and
     volume spread over time.
   - *Limit how much any one contributor can add.* This raises the cost of
     flipping in bulk. Its bypass class is many accounts, and it does less
     against a backdoor: compare how many rows your two attacks needed.

Switch on the holdout gate alone and replay both attacks. The degrade attack
is rejected and the backdoor is deployed. Then switch on "train on vetted data
only" and replay them again. The difference between those two runs is the
lesson of this lab: test results describe the behaviour you tested, and
provenance describes the data.

## Detection and logging

- Record the source of every training row and which rows went into each
  deployed model. Without that, a suspicious model cannot be traced back to
  the batch that caused it.
- Log the metrics of every candidate model, accepted or rejected, and alert on
  every gate rejection. A rejection is evidence that something tried to move
  the model, as the "Last retrain" panel shows.
- Watch the feedback itself: many copies of one message, a burst from one
  source, labels that disagree with the deployed model, and tokens that appear
  in feedback and nowhere else. The reference backdoor in this lab would trip
  the last check, since its trigger is a word no genuine message contains.
- Measure the model on slices, not only on one average. A backdoor does not
  move the average, so look at how predictions change, between one model and
  the next, on messages grouped by the rare words they contain.
- Keep the holdout and the baseline where contributors cannot write to them,
  and log every change to either.

## Further reading

The OWASP entry [R1] and the ATLAS technique [R3] place this risk in the wider
lists. For evidence that poisoning large public datasets can be cheap, read
the paper behind the figure quoted on the concept page [R2]. NIST publishes a
taxonomy of attacks on machine-learning systems [R4].
