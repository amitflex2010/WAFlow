# 0011: Answer quality is measured by test sets, graded by a model and overruled by a person

**Status:** accepted (Sprint 11)

**Decision:**
- Every decision says whether the facts and documents held what was asked (`knowledge`). `not_found` questions are
  listed for the business. Handoffs, action requests, complaints and failures are not.
- The super admin writes up to 50 test questions per business, each with how it should behave. A run copies them, so
  old results do not change. One job answers one question, so live messages are not held up.
- A second call to the same model grades free-text replies against the instructions, facts and excerpts. The
  business's canned replies are not graded. The super admin's verdict replaces the grader's.
- Runs use the platform's key, send nothing, count no AI conversation and are left out of the business's figures.

**Measures.** Unsupported-claim rate: replies with an unsupported claim, out of replies making claims. Behaved as
expected: per question. Handoff precision: handed over and should have, out of handed over; recall: out of those that
should. Declined when it should. Expected document found. Tokens and latency. There is deliberately no single score.

**Consequences:** A model grades a model, so read the verdicts before trusting the rate. Results differ between runs
because the model does. Only single questions are tested. The super admin sees replies and document excerpts on this
screen, which other platform screens never show; customer messages still appear nowhere there.
