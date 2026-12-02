# sarvamai/akshar#591 — labelled findings

Reviewed head `7084583`. Reviewer `glm5.3`, verifier `gemma4`, passes on, merge step on, profile low/0.5.
11 raw findings merged into 6. Labels come from a triage the user supplied; a PR's head moves, so rerunning will differ.

| # | Finding | Label | Notes |
|---|---|---|---|
| 1 | Entitlement bypass: `review=true` is not gated by the tier's `extract_review` capability | valid, most important | Not worse than pre-PR prod (all short Basic jobs were reviewed), but lets a caller choose what the tier refuses. Fix: refuse without the capability, same check on rerun. |
| 2 | Review silently dropped on rerun/start when the flow moves off locate | valid, low | Needs a flow change between intake and rerun. Fix: same 409 guard as mode. |
| 3 | A tier-table `basic_review` setting is a silent no-op (`withExtractMode` overwrites it) | valid, low | Different from "dead code in `Over`" (that framing was wrong). Fix: doc note or reject the key on load. |
| 4 | Rollout order: new worker before new control plane reviews nothing | accurate but intended | Unasked Basic jobs not being reviewed is the PR's new default. Answer it, do not change code. |
| 5 | No engine log when a requested review is skipped | valid, low | Over the page cap / no review model / `MAX_PAGES=0` never reach SigNoz. |
| 6 | No direct test of `basicReviewSkip` | valid, trivial | A 0-page document already falls through to the generic reason. |

Earlier runs on this PR (`sarvam-105b` reviewer and verifier, no passes) found none of 1, 2, 3, 5 or 6, and posted a finding on `ExtractTuning.Over` that the triage called wrong.
Score for this configuration: 5 of 6 merged findings valid and actionable, 1 accurate-but-intended, 0 wrong.
