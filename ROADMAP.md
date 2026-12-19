# Roadmap and task ledger

**Current milestone · Phase 0.** The design foundation is in place. There is no local Rust implementation, CI proof result or reproduced performance result at this revision. Rabia-RS supplies upstream code and Dragonboat provides a design reference. Begin **R0 and I0 in parallel**. The researcher manages Agent Rabia, Agent Infra and Agent Paxos directly. The architecture advisor reviews the shared contracts. [AGENTS.md](AGENTS.md) is the entry point for new contributors.

Progress is tracked by acceptance evidence. **Ready** means a task can start. **Waiting** names an unmet dependency. **Active** requires an owner and branch. **Accepted** requires a reviewed revision and evidence, including the narrower scope of any conditional claim. Update the row when its status changes. A missing performance run leaves performance open and need not block unrelated work.

## Source pins

| Source | Revision | Role |
|---|---|---|
| [Rabia-RS V14](https://github.com/ltseng3/rabia-rs/tree/199ac463020c12c445bfa92da183d78e7765fa3b) | `199ac463020c12c445bfa92da183d78e7765fa3b` | Scalar reference, batching and historical throughput control |
| [Rabia-RS V15b.6](https://github.com/ltseng3/rabia-rs/tree/b0b058dc8ae3227ba235836b41edb1a4f4905053) | `b0b058dc8ae3227ba235836b41edb1a4f4905053` | Initial extraction candidate, payload handling, spreader and recovery |
| [Dragonboat worker implementation](https://github.com/lni/dragonboat/blob/076c7f6497dcc18880aed6323246d5079661942c/engine.go#L128-L219) | `076c7f6497dcc18880aed6323246d5079661942c` | Design inspiration for a later scheduling study |

Use the exact revisions even if branch heads move. Check original author and third-party permissions before importing material. A public repository and a successful CI run alone settle neither reuse rights nor proof scope.

## Phase 0

**Goal** — get from a known upstream revision to a reproducible control with a small, explicit extraction plan. Preserve useful existing tests and proof gates. No new general-purpose testing framework.

| ID | Owner and status | Deliverable and acceptance test |
|---|---|---|
| R0 | Agent Rabia · Ready | Trace one real scalar request and one recovery path in each pinned Rabia-RS revision. Classify source as reuse, adapt, reference or missing. Map caller to proof root and open premise. Identify the smallest buildable compatibility path and record all semantic differences. |
| I0 | Agent Infra · Ready | Map the pinned benchmark runner, client, deployment, measurement windows and archives. Recover the actual configuration if artifacts permit. Define the shared run record and validate one local case or archived trial before requesting a cluster run. |
| B0 | Both · Waiting on R0 and I0 | Agree on one upstream revision, build and workload, one command or manifest per role, readiness signal, trial boundaries, failure reporting, counter meanings and artifact layout. Document an unavailable historical setting as unknown. |
| I1 | Agent Infra · Waiting on B0 | Establish repeated baseline trials on authorized hosts. Package manifests, raw outcomes, code and binary hashes, dispersion and failures. If hosts are unavailable, record a pending baseline and preserve a runnable plan. |

**R0 handoff.** Include an upstream path and symbol table, verified call graph gaps, source and tool pins, provenance concerns, a plan for the first runnable change and the exact inputs needed from Agent Infra. Specifically resolve how Rabia-RS counts self, identifies retries, disposes of staging and maps lane-local slots. Return a recommendation before importing the runtime. No protocol redesign in R0.

**I0 handoff.** Return a compatibility manifest, example result record, missing historical inputs and any client or harness bottleneck. The first campaign needs reliable end-to-end measurements. Retain existing checks. New simulation, broad fault injection and a microbenchmark suite wait until Phase 5.

## Phase 1

**Goal** — a running, measured library-based Rabia with an explicit verified boundary. Runnable intermediate versions remain useful. Distinguish them from the final safety claim.

| ID | Dependency and status | Owner and evidence required |
|---|---|---|
| R1 | B0 · Waiting | Agent Rabia brings up one behavior-preserving `COMPAT` service. Record source provenance and lockfiles. Reproduce applicable upstream build, regression and formal checks. Agent Infra compares the baseline server with the import when I1 is available. |
| R2 | R1 · Waiting | Extract one concrete seam at a time. Start with a checked kernel and its actual caller. Show that local self-count has evidence. Preserve protocol traces, deployment and workload. Pair each measured extraction with the preceding build. |
| R3 | R2 and D05 resolution · Waiting | Introduce `REF` in separate changes for request identity, full-copy readiness, reference-only ordering and repair. Reuse the existing KV and log where compatible. Show the lost-reply, hole and origin-loss examples. Audit every message variant for repeated payload bytes. |
| R4 | R3 · Waiting | Close the Rabia proof chain through the chosen byte boundary and client history. Record every assumed boundary and open link. Independent reviewer attempts to falsify the claim. If a proof stalls, identify the missing implication and limit the claim to the last checked boundary. |

**Measurement rule.** Compare at the baseline concurrency to attribute extraction effects. Report the serialized reference separately. A switch of semantics, pipeline width or payload size cannot be attributed to a library abstraction. No fixed percentage regression threshold is justified before baseline variation is measured.

## Phase 2

| ID | Dependency and status | Owner and evidence required |
|---|---|---|
| P1 | R4 boundary review · Waiting | Agent Paxos implements single-decree Paxos per slot on the reviewed service. Prove highest-accepted adoption, agreement, learning and higher-ballot recovery. Any shared interface change includes the Rabia impact and affected reruns. |
| P2 | P1 · Waiting | Agent Paxos adds the distributed initiation policies and a fixed-proposer control. Agent Infra compares Rabia and per-slot Paxos with matched service and budgets. Record conflicts, useful slots and proposer work. |

The first additional engine is the test of the library. Share a proven component when its preconditions hold. Keep protocol-specific evidence and recovery rules explicit.

## Phase 3

| ID | Dependency and status | Owner and evidence required |
|---|---|---|
| M1 | P2 · Waiting | Agent Paxos adds fixed-leader Multi-Paxos with actual range promises, complete accepted maps, activation, fencing and a projection to individual slots. Exercise nonempty accepted history. |
| M2 | M1 · Waiting | Agent Infra publishes matched curves for all four arms. Include time to first completion and stable operation. The fixed-proposer control still prepares each slot. Explain forwarding costs. |

## Phase 4

**X1 · Waiting on M2.** Study client grouping, consensus batching, transport coalescing, pipeline depth, immutable payload sharing and ready-work scheduling. Agent Infra coordinates measurements with the relevant author. Start with one variable. Add selected interactions after observing the controlling bottleneck. Existing upstream mechanisms may have been active since R1. Preserve an off setting or state why a comparison is infeasible.

For each mechanism publish a small reference note with the hypothesis, workloads, candidate and control, expected failure, proof delta, trust delta, observations, uncertainty and limits. A negative finding is a result.

## Phase 5

**F1 · Waiting on matched engines and the chosen X1 profiles.** Agent Infra and protocol authors add deterministic simulation, fault injection, component microbenchmarks and adversarial schedules. Measure lag growth, recovery bandwidth, service under load and eventual drain. Prove or delimit progress for Rabia and per-slot Paxos. Separate fixed-prefix recovery from pending-request completion and keeping up with an advancing log.

Basic recovery and targeted regression cases are part of R3 and P1. This phase expands the evaluation.

## Phase 6

**EXT1 · Waiting on explicit profile decisions.** Consider quorum reads, durable writes and offloading one at a time. Each needs a new specification, failure model where applicable, proof obligations and paired evaluation. Retain ordered reads and volatile execution as controls. Do not silently bundle restart or election into these studies.

## Before making a public research claim

Link the precise [verification row](VERIFICATION.md), [trusted boundary](TRUSTED_BASE.md) and [experiment record](EXPERIMENTS.md) to the same source tree and profile. Have a fresh reviewer reproduce the critical path and inspect the limits. Preserve uncertainty, failures, negative results, attribution and exact commands. Keep prose and diagrams aligned with the artifact that another lab can run.
