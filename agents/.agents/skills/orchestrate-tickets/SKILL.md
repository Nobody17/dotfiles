---
name: orchestrate-tickets
description: Orchestrate ticketed specs through Herdr with Opus workers, Codex or agy reviews, and a fresh integrator per ticket.
disable-model-invocation: true
---

# Orchestrate tickets

The invoking Claude or Codex session is the **orchestrator**. Execute an existing spec and its tickets through independent Herdr sessions. Final history has one commit per implementation ticket, with ticket reviews before integration and a whole-change review at the end.

## 1. Prepare the run

Read the repository instructions, tracker configuration, spec, and all tickets. Resolve missing references and dependency cycles before dispatch. Use existing tickets from Matt Pocock's spec/ticket workflow; keep their acceptance criteria authoritative. Check the spec and referenced code for models and interfaces shared across tickets. Record one owning ticket and its consumers for each in the ledger, and resolve their implementation dependencies before dispatching the affected tickets.

Read the installed `herdr` skill and satisfy its environment check before controlling panes. Discover commands from the installed CLI. Resolve the installed `cross-review-code` skill and record its absolute path. If either dependency is unavailable, report the missing dependency and pause launch. When the `herdr-pane-mute` skill is installed, mute each pane you create for a delegated agent before that agent starts, as the skill describes.

Use these defaults unless the user supplies an override:

- Ticket workers and integrators: Claude Code, `claude-opus-5-5`, installed effort default.
- Reviewer agent: Codex. When the user asks for agy, set `config.reviewer` in the ledger to `agy`; the assignment templates pass it to every review. Start one agy session before dispatch to confirm that agy is logged in.
- Concurrency: four ticket workers and one integrator. Review sessions are additional.
- Base branch: the repository's development branch; resolve ambiguity before creating branches.

Choose a short run prefix for agent names, such as `nb-`, and record it in the ledger. Start each delegated Claude Code session with [`scripts/launch-agent.py`](scripts/launch-agent.py) and a name with that prefix: it creates the tab without focus, records it write-ahead, mutes the pane, pins the model, and turns prompt suggestions off; without `--ledger` and with `--prompt-file` it starts a side session outside a run in one call (a pane read shows a suggestion as unsent text in the input line, the same as typed input). Check native launch flags with local help when the script fails. Take user decisions only from the user's messages to you. List the commands that tickets need and that the permission mode can block, such as builds of downloaded code and package managers, and get allow rules from the user before dispatch. Pin the requested model, inspect the actual model after startup, and report any substitution before assigning work. The orchestrator retains its current harness/model. All delegated work, including nested reviews, uses Herdr sessions.

Pin the base SHA. The starter ledger watches the base branch: a `resource base new: base moved: <sha>` event means that it got commits from outside the run. Tell the user at once, and plan the rebase of the run onto the new tip for finalization. Create a run-owned integration branch and worktree, preserving unrelated work. Follow repository setup for separate runtime resources such as ports, databases, and containers. Record the repository command that stops and removes the runtime resources of one worktree. Record the commands for ticket checks, fast integration checks, and final full validation. Derive them from repository configuration. List every suite that the repository's check command leaves out, such as browser or system tests, under `validation.final_once_validation`: these run once, on the final tip, and at no other stage. Give integration checks a concrete time budget, defaulting to 60 seconds total; a check that exceeds it remains incomplete. Resolve mandatory checks that cannot fit the policy before dispatch. Compare the disk space that parallel builds and caches need with the free space. When space is short, share build caches between sessions and record a minimum of free space in the ledger and in each assignment. Size the heavy-job slots, the review time per job, and the resource checks as [shared resources](references/resources.md) describes, and write every heavy command of each assignment (tests, builds) through [`scripts/heavy-job.py`](scripts/heavy-job.py).

Create a persistent run directory outside tracked source, reachable by absolute path from every worktree, with [`scripts/init-ledger.py`](scripts/init-ledger.py): it writes the starter ledger and prints the keys that still need a value. Change the ledger only as parsed JSON, never by text replacement, and list in `validation.must_contain` the texts that each command must keep. The orchestrator alone writes its ledger. Record:

- Spec/ticket references, pinned base, configuration, user decisions and allow rules, validation commands and budgets, heavy-job policy and resource checks.
- Integration branch/worktree, last validated SHA, and exclusive integrator owner.
- Per ticket: dependencies, expected edit scope, status, worktree/branch, starting SHA, Herdr IDs, submitted SHA, integrated SHA, and test/review evidence.
- Resource ownership and cleanup status, including reviewers, candidate worktrees, runtime resources, and local branches with their recorded tips created by delegated agents.

Use `pending → working → reviewed → integrating → integrated`, with `blocked` retaining its reason and previous stage. Each assignment names a handoff path under `<run>/handoffs/`; the delegated job writes its complete handoff there and replies with the path. Delegated agents send all other messages as files in `<run>/messages/` ([messages](references/messages.md)). When an agent answers only on screen, read its reply with [`scripts/last-reply.py`](scripts/last-reply.py); read the pane itself only for what the transcript lacks, such as dialogs and API errors. List the run's sessions with [`scripts/list-agents.py`](scripts/list-agents.py) `--prefix <run prefix>`. Wait for results with [`scripts/watch-run.py`](scripts/watch-run.py) `<run> --prefix <run prefix> --once --timeout-minutes 60 '--ignore-gone=-rev$' --ignore-message '^[if][0-9].*-ready\.md$'` as a background command. The two patterns drop events that need no action: closed reviewer sessions, and the ready messages of integrators and finalizers. It exits on the first handoff, message, agent state change, or resource alarm, and its state file keeps the events that occur between two calls; start it again after you handle the events. Handle alarms as [shared resources](references/resources.md) describes. Validate evidence before advancing the ledger. Keep the ledger write-ahead: record each decision and transition before you act on it. On resume, and after each context compaction, reconcile the ledger with Git and live sessions before your next action.

**Ready:** every ticket is readable, dependencies resolve, shared model and interface ownership is assigned, launch settings are known, and the ledger identifies the integration branch, validation policy, and measured heavy-job policy.

## 2. Dispatch the frontier

The **frontier** contains tickets whose blockers are integrated and have passed integration checks. Start independent frontier tickets up to the worker limit. Serialize overlapping edits, shared migrations, lockfiles, and incompatible interface assumptions. Reassess overlap when workers discover it.

Create each ticket branch/worktree from the latest validated integration SHA. Local ticket references must be absolute paths accessible from that worktree; preserve their linked context. A ticket must provide its acceptance criteria and any needed spec reference. Resolve missing context before launch.

Dispatch each frontier ticket with [`scripts/dispatch-worker.py`](scripts/dispatch-worker.py) `--ledger <ledger> --ticket <id>`. It performs the steps of this section in order and records them write-ahead; after the worker's `ready` message, the same call with `--send-ticket` sends the ticket path. The repository's worktree commands come from `commands` in the ledger ([`scripts/run_steps.py`](scripts/run_steps.py) lists the keys).

Start a fresh worker at its worktree with the launch script. Render its assignment file with [`scripts/render-assignment.py`](scripts/render-assignment.py) from a run-owned template per role, so that it contains its worktree, starting SHA, owned scope, validation commands, resolved review-skill path, and handoff path. Bootstrap it with the absolute paths to [the worker instructions](references/worker.md) and its assignment file. Wait for its `ready` message, then send **only the ticket file path or URL** as its task message. Pass context pointers, never an orchestrator-written replacement for the ticket.

When invoking a slash skill through Herdr, send the slash command alone, wait for it to load, then send task text separately. Use plain-file role instructions for bootstrap; they do not depend on slash expansion.

Read the worker's handoff file. Verify its submitted SHA, clean worktree, passing ticket checks, and completed review before queuing it. Keep the worker available for source fixes until integration succeeds; then retire it under the cleanup policy below. Retire completed review sessions once their verdicts are saved.

**Reviewed:** the current submitted tree passes ticket checks and `cross-review-code` reports no open findings for that tree.

## 3. Integrate one ticket at a time

Start each ticket integration with [`scripts/start-integration.py`](scripts/start-integration.py) after you verified the worker handoff; give expected conflicts and extra test files with `--note`. Close it with [`scripts/finish-integration.py`](scripts/finish-integration.py) after you verified the integrator handoff; pass each reviewer tab of the handoffs with `--close-tab`. The two scripts perform the lock, ledger, session and cleanup steps of this section; their `--help` gives the order. Finalizer and recovery jobs take the same slot by hand.

Acquire the exclusive integration slot with atomic directory creation at `<run>/integration.lock`. Record the assigned job and session IDs in it. While occupied, only that integrator changes integration history. Independent ticket workers can continue.

For each queued ticket, start a **fresh** integrator session in its own Herdr tab. Bootstrap it with [the integrator instructions](references/integrator.md) and an assignment containing the lock path, ticket reference, submitted/start SHAs, worker handoff path, current integration SHA, worktree paths, validation policy, and its own handoff path. Obtain the worker's idle, clean handoff before changing its history. Keep submitted commits reachable through run-owned recovery refs.

After success, read the integrator's handoff file and verify the reported integration SHA and validation result. End the integrator session. Before releasing the slot, confirm that it and its Git/test processes have exited and the worktrees have no unfinished Git operation. Then update the ledger and frontier. Each subsequent ticket, recovery, or history-rewrite job gets a new session.

After each accepted integration, close its completed worker and integrator resources and remove unused ticket/candidate worktrees and integrated local branches under the cleanup policy. Perform this cleanup during the run, before dispatching replacement workers.

On timeout, inspect the existing owner before taking action. Preserve the lock while ownership or Git state is unresolved. After confirming the old process has exited, transfer the occupied slot to a fresh recovery integrator. It must finish or abort the recorded operation before accepting other work. A timeout or an idle badge alone never releases ownership.

**Integrated:** the branch advanced by exactly one ticket commit, its fast checks passed on the resulting tree, and the integrator has exited.

## 4. Validate the whole change

Once all tickets are integrated and no workers/reviewers are active, acquire the same exclusive slot and launch a fresh finalizer with [the finalization instructions](references/finalize.md). Pass the pinned base, integration tip, ticket-to-commit mapping, reviewer agent (`config.reviewer`), handoff paths, full validation commands, and its own handoff path.

Record its final commit mapping, review result, and full-suite evidence. Apply the same exit and lock-release rules. If it hands back an unfinished rewrite or further repairs, launch a fresh recovery/finalization job with its evidence.

**Complete:** final history verifies one commit per ticket, `cross-review-code` has no open findings for the final range, and full validation passes on the final tree. Report branch/SHA, ticket outcomes, checks, and any unresolved limitations; name each suite of the repository that did not run on the final tip. Commit work that reaches the deliverable branch after this point only after `cross-review-code` has no open findings for it, or report it as not reviewed. Locally integrated tickets remain distinct from tracker closure. When the tracker is local files, set the status of each ticket file to done with the branch and final SHA. Perform remote publication, PR changes, or writes to a remote tracker only when included in the user's authorized workflow.

## Retire unused resources

Close agents and remove worktrees and integrated local branches as soon as their assignment is complete and nothing still needs them. Cleanup belongs to the orchestrator; confirm that each handoff file is complete before closing its session.

1. End run-created agents, reviewers, and related processes, then close their Herdr panes and empty run-created tabs. Preserve user-owned or borrowed sessions; release their assignments instead.
2. Stop and remove the runtime resources of each worktree with the recorded command, and confirm that none remain. Containers keep running after their agent exits, so the process check below does not find them. Verify that each worktree is clean, has no unfinished Git operation or active process, and its work is integrated or preserved through recovery refs. Save needed untracked or ignored files, such as unique reports and local configuration, outside the worktree before removing it through Git. Preserve dirty or unresolved worktrees and record the specific reason they remain. Delete run-owned build outputs and caches outside worktrees once no remaining step needs them.
3. For unused local ticket, candidate, or integration branches, follow [branch cleanup](references/branch-cleanup.md). Delete only branches whose complete changes are verified as integrated and whose exact tips are preserved by recovery refs. Run [`scripts/retire-resources.py`](scripts/retire-resources.py) for steps 2 and 3, with `--dry-run` first: it refuses dirty worktrees and unproven branches, keeps each tip in a recovery ref, and prints the results for the ledger. When an integrator changed the ticket patch (a resolved conflict, a line adapted to another ticket), the script refuses the branch; read the range-diff of the dry run with `--accounted <branch>=<start>:<integrated>`, account for every difference against the integration handoff, then run it with that option.
4. Record closed session IDs, removed worktree paths, and deleted branch names with their old SHAs and recovery refs in the ledger. Keep recovery refs, the ledger, and useful evidence independently of live resources.

Keep the shared integration worktree while integration, final validation, or a required handoff still needs it. Remove it after those tasks finish unless the user requested that it remain. Keep the final integration branch as the deliverable until its changes are integrated into the intended target branch and the branch-cleanup checks pass. Apply the same cleanup to finalizer and review resources at the end. If later findings need an agent or worktree that was retired, create a fresh one from the recorded refs.
