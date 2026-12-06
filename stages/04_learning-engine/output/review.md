# Parked for Michael

Stage 04 (the learning engine) is built and checked in the cloud. These are the choices made on your behalf and the things only you or your Mac can do. None stops stage 05 from starting. They are in the order I would look at them.

1. **The gate and GitHub.** This branch, `stage-04-learning-engine`, has not been through no-mistakes on your Mac, and it sits on top of `stage-02-data-model`, which is on GitHub but not merged. Stage 02 has to go through the gate first.

2. **GraphDB has never been run against this engine.** Docker does not run in the cloud sandbox. The engine's GraphDB adapter is tested against a stand-in I wrote from the documentation. On your Mac, from `stages/04_learning-engine/output`: `docker compose up --build`, then from the workspace root `GRAPHDB_TEST_URL=http://localhost:7200 GRAPHDB_TEST_REPOSITORY=learning-platform-test uv run pytest stages/04_learning-engine/output/engine`. That runs every store test against the real thing. The compose file, the Dockerfile and the repository settings have never been started either, so expect the first run to need a fix or two.

3. **Write load.** The spec lists this as a risk and it is real. Every answer rewrites and re-checks the learner's whole graph. On the build machine, recording one answer takes 0.02 seconds for a new learner, 0.16 seconds at 100 answers and 0.66 seconds at 300, and it keeps growing. That is fine for the validation study and not for a year of daily use. The fix is to check and write only what changed, or to batch; both need care (see `handoff.md`). GraphDB's own speed is unmeasured.

4. **The engine has no login.** It trusts whoever calls it. It must sit behind the app's server and never be reachable from the internet. Stage 05 has to keep it that way.

5. **How much to lean on similar learners.** A new learner starts from what worked for learners in the same age band, counted as worth at most 4 of their own results. I set 4 by hand. In the simulation a stronger lean did better in every world tried (table in `simulation-report.md`), but the made-up world has age bands that really are alike, so it would. Options: keep 4 until there is real data (what I did); raise it to 10 now; raise it to 30. My recommendation is to keep 4 and tune it in the validation study.

6. **What trying other approaches costs.** If the default approach is in fact best for everyone, the chooser does worse than always using the default: 0.637 against 0.714 on delayed recall in the simulation. That is the price of finding out. It shrinks as the lean on similar learners grows.

7. **The rule of five.** Other learners' results shape a new learner's starting point only when at least five similar learners have results, so that no one learner's results can be read off another's. Five is my number.

8. **The memory fit is slow, and cannot tell "forgot" from "never learned".** After about 300 reviews the fitted forgetting rate is a quarter closer to the truth than assuming everyone is the usual learner (`simulation-report.md`). A learner who fails reviews because the concept never went in will be read as forgetting fast.

9. **Things the data model has no place for.** Changing these means changing the spec doc and rerunning stages 01 and 02, so I worked around them:
   - A preference ("no analogies from my interests") is stored as a fixed sentence in the correction's free text, and recognised again by that sentence.
   - Only the choice of teaching approach is stored as a decision. "Do your reviews first" is explained to the learner but not stored.
   - A delayed result is stored as one number, the reward, not as its three parts.
   - The BKT settings (slip, guess, how strongly evidence flows along prerequisites) are in the engine's configuration, the same for every concept.

10. **One engine process.** Two answers for the same learner are kept in order by a lock inside the process. Running two engines side by side could lose a record, and one engine would go on counting a learner deleted through the other in its starting beliefs for up to a minute (in memory only; nothing is stored).

11. **Where this differs from the spec's wording.** The chooser's "context" is small (first teaching or teaching again, per learner; similar means same age band). Events are our own shapes, stored as xAPI-based records. The concept the engine teaches next can be one the map does not yet show as "ready". Details in `handoff.md`.

12. **Stage 02's note about GitHub is out of date.** Its `review.md` says the newest commits are not on GitHub. They are now: you chose to push them, and the branch is complete there.
