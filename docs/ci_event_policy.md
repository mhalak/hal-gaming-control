# GitHub Actions event policy

The repository uses eight stable workflow identities. Required status check names must be unique across those workflows.

- **Pull requests:** every workflow runs on `pull_request` and uses a per-workflow, per-PR concurrency group. Newer revisions cancel in-progress obsolete runs of that workflow on the same PR. Do not bypass failing checks.
- **Default branch:** every workflow also runs on `push` **only for `main`**, retaining the post-merge safety gate. Each `main` run has a unique concurrency group (via `github.run_id`) and cannot cancel another main run.
- **Security:** CodeQL and Security CI retain their Tuesday schedule and manual `workflow_dispatch`. HACS validation and Python code quality retain manual dispatch. Each scheduled or manual run has its own group and is never canceled by an unrelated PR.
- **Check names:** the two formerly ambiguous `runtime` checks have explicit distinct names (`HA runtime` and `Direct MQTT runtime`). The code-quality workflow runs `tests/test_ci_event_policy.py` with its existing quality-gate tests to protect this contract.

## Backlog from earlier revisions

This policy affects **new runs evaluated against the revised workflow**. It does not retroactively cancel hundreds of already queued runs created under the old unlimited-push configuration. Owners with GitHub Actions write access can cancel obsolete runs on the Actions page; do not cancel runs from `main` or the latest PR revision. If a queued PR was created before this policy reached `main`, it may require one deliberate head update after this change is merged to receive the newer definition.

When reviewing feature PRs, merge only after all required checks pass on the **exact latest head SHA**. A passing old SHA or a still-queued check is not approval.

The same workflow also runs `tests/test_repository_identity.py`, which keeps the repository slug (`mhalak/hal-gaming-control`) and public product name (**HAL Gaming Control**) consistent and confines the previous names to the explicitly historical documents listed in that test.


## Repository-level main protection (#133)

CI execution is not itself branch protection. An authorized repository administrator must enable an active branch ruleset (or equivalent classic protection) targeting only `refs/heads/main`. Verify the ruleset and actual check-run contexts through the GitHub API before claiming enforcement.

Proposed policy for this public, owner-maintained repository:

- Require pull requests and strict up-to-date successful checks; bind required checks to GitHub Actions as the expected source. Require all applicable PR jobs below, not just a dependent aggregation job that may be skipped if its prerequisite fails.
- Block direct pushes that bypass PRs, force pushes and deletion; no administrator or bot bypass. Retain squash merge and existing reviewed PR workflow. Start with zero mandatory third-party approvals so an independent reviewer is not artificially required for the sole maintainer's own PR; manual/agent review per AGENTS.md is still required. A different approval count is an owner decision.
- Do not require the `reuse` jobs, which are deliberately main-push-only, or publication/signing/pages jobs. The repository is public, so HACS validation is applicable. If visibility or workflow names change, revisit the rule.
- Enable CodeQL code-scanning merge protection for high/critical new security alerts where supported; inspect existing findings and document any blockers. A successful CodeQL scan is not evidence of zero alerts. Do not bypass existing quality gates.

Expected check-run contexts (verify these exact names and source on the final successful PR, using the Checks API or GitHub UI):

| Workflow | Required checks |
| --- | --- |
| HA integration CI | `unit`, `HA runtime` |
| Direct MQTT runtime CI | `Direct MQTT runtime` |
| Recorder coverage CI | `coverage` |
| Windows agent CI | `test (ubuntu-latest)`, `test (windows-latest)` |
| HACS validation | `package`, `validate-hacs`, `hassfest` |
| Security CI | `Gitleaks`, `Bandit`, `pip-audit`, `PSScriptAnalyzer`, `Dependency Review` |
| CodeQL | `CodeQL Python` |
| Python code quality | `complexity`, `ha-coverage`, `windows-coverage-data (ubuntu-latest)`, `windows-coverage-data (windows-latest)`, `windows-coverage` |

After activation, use a disposable PR with an intentional test failure to verify the merge is blocked (no bypass), then restore the passing version and verify the merge is permitted once exact latest checks are green. A safe documentation-only final diff is sufficient; do not merge a deliberately failing candidate, create a real destructive push test, or modify deployment settings. Record actual ruleset ID, configured contexts and observed red/green mergeability in #133. Main-push verification/reuse and release guards remain unchanged.

GitHub references: [About protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches), [ruleset configuration](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository).
