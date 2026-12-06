---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Privacy, safety and hosting

The platform is private by design: learners own their data, can see all of it, and can delete it in one step.

- **Age.** 13 and up only, checked at sign-up. Under-13s are out of scope.
- **Minimal data.** A pseudonymous learner id, age band, stated interests and accommodations. No real names are needed in the learner graph.
- **Visible and deletable.** The profile screen shows everything the engine believes and why. Delete drops the learner's named graph and their logs.
- **No ads, no profiling for marketing,** and no sale of learning data.
- **Sensitive needs.** Accommodations are stored only when the learner, a parent or a teacher sets them, and they are never inferred.
- **Hosting.** Containers on Fly.io or AWS in a UK or EU region. GraphDB free edition to start, moving to a paid edition when scale or clustering needs it.
- **Model data.** Calls to Claude go through the API with no training on customer data; prompts carry the pseudonymous id only.
- **Law.** UK GDPR and the ICO's guidance for online services likely to be used by children (the Children's Code still applies in part to 13 to 17 year olds). A data protection impact assessment is written before the validation study.
