# Parked for Michael

Choices made on your behalf so the build could go on. None blocks later stages. Say if any should change; the sooner, the cheaper.

1. **The base address.** Every address starts with `https://learning-platform.example/`, a placeholder. A domain you own is needed before real data is stored, because changing it afterwards means rewriting every triple.
2. **The starter list of accommodations.** Shorter sessions, frequent breaks, extra time, reduced text density, read aloud, low-distraction layout. They name an adjustment, never a diagnosis. Is the list right?
3. **May a person review their own draft?** Allowed today, because a founder writing content by hand would otherwise need a second person. A review that names software is always refused.
4. **How reviewers are named.** A pack is public. The review screen should give reviewers a role or pseudonym ("Reviewer A"), both as their label and in their address, not a real name. No check can enforce this; it is a rule for stage 03.
5. **The gate.** This branch was built in the cloud and has not been through no-mistakes on your Mac. The branch is `stage-02-data-model`, with no pull request open. Its commits after round 4 of the review are not on GitHub: the workspace rule is never to push to `origin` directly, so that push was blocked and needs your say-so. A copy of the whole branch is kept as a git bundle in the project files.
6. **GraphDB itself was not run.** It could not be downloaded in the build sandbox. Every query was run on RDF4J, the engine inside GraphDB, with the same results as the tests. The first stage that starts a real GraphDB loads these files into it as its first job.
