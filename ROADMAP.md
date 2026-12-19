# Roadmap and task ledger

**Next assignments · R2.1 and I1.2 in parallel.** Agent Rabia works from the frozen R1 code. Agent Infra revises the offline pilot on the I1.1 code. The PI directs both agents and runs the CloudLab experiments. No performance result or end-to-end safety proof has been established. Use [AGENTS.md](AGENTS.md) for shared guidance and [the operator model](EXPERIMENTS.md#operator-model) for experiment requirements.

Progress is tracked by acceptance evidence. **Ready** means a task can start. **Waiting** names an unmet dependency. **Active** requires an owner and branch. **Accepted** requires a reviewed revision and evidence, including the narrower scope of any conditional claim. Update the row when its status changes. A missing performance run leaves performance open and need not block unrelated work.

## Source pins

| Source | Revision | Role |
|---|---|---|
| [Rabia-RS V14](https://github.com/ltseng3/rabia-rs/tree/199ac463020c12c445bfa92da183d78e7765fa3b) | `199ac463020c12c445bfa92da183d78e7765fa3b` | Scalar reference, batching and historical throughput control |
| [Rabia-RS V15b.6](https://github.com/ltseng3/rabia-rs/tree/b0b058dc8ae3227ba235836b41edb1a4f4905053) | `b0b058dc8ae3227ba235836b41edb1a4f4905053` | Scalar `COMPAT` baseline and R1 import source |
| R1 | [`57bcb0e3268b0a6fff4d8f25476000a0ec21d99f`](https://github.com/ltseng3/smr-rs/commit/57bcb0e3268b0a6fff4d8f25476000a0ec21d99f) | Frozen Rabia import and base for a separate R2.1 branch |
| I1.1 | [`005b1e10ef33193995a8aef8985a6021ac728a63`](https://github.com/ltseng3/smr-rs/commit/005b1e10ef33193995a8aef8985a6021ac728a63) | Reviewed Infra candidate and base for I1.2 |
| [Dragonboat worker implementation](https://github.com/lni/dragonboat/blob/076c7f6497dcc18880aed6323246d5079661942c/engine.go#L128-L219) | `076c7f6497dcc18880aed6323246d5079661942c` | Design inspiration for a later scheduling study |

Use the exact revisions even if branch heads move. Check original author and third-party permissions before importing material. A public repository and a successful CI run alone settle neither reuse rights nor proof scope.

## Phase 0

**Goal** — get from a known upstream revision to a reproducible control with a small, explicit extraction plan. Preserve useful existing tests and proof gates. No new general-purpose testing framework.

| ID | Owner and status | Deliverable and acceptance test |
|---|---|---|
| R0 | Agent Rabia · Accepted | Traced the scalar path, recovery and verification gaps. Selected V15b.6 for the first import and retained V14 as a historical reference. |
| I0 | Agent Infra · Accepted | Mapped the benchmark client, runner, measurement windows and archives. The historical results motivate a fresh baseline. |
| B0 | Both · Accepted | Agreed on the scalar control below, readiness, trial boundaries, counter meanings and failure reporting. Apply [D11](EXPERIMENTS.md#operator-model) to all runs. |
| I1.1 | Agent Infra · Revise | Planning and offline accounting reviewed. The pilot still needs reliable handling of failure, profile coverage, missing responder evidence and inconsistent trial records. |
| I1.2 | Agent Infra · Ready | Revise `experiments/compat/` and the PI runbook. Exercise [pilot checks](EXPERIMENTS.md#pilot-checks) and [E0 pairing](EXPERIMENTS.md#e0-pairing) on offline fixtures. Include a valid pair without any binary hashes and an invalid pair with contradictory trial IDs. |
| I1 | PI and Agent Infra · Waiting on I1.2 review | PI runs the pilot in stages. Agent Infra reports the full-workflow baseline with revisions, build settings, manifests, raw outcomes, dispersion and failures. Retain incomplete attempts. |

**B0 control.** Start fresh on V15b.6 with three replicas, a separate controller, three benchmark client hosts and 384 connections. Use 1.3 million offered scalar operations/s, transport groups up to 64, consensus batches up to 128 and profiling enabled. Use 2 s warmup, a 2 s gap and a 10 s measurement interval. This fixed load cannot establish maximum capacity. Keep historical results as context.

## Phase 1

**Goal** — a running, measured library-based Rabia with an explicit verified boundary. Runnable intermediate versions remain useful. Distinguish them from the final safety claim.

| ID | Dependency and status | Owner and evidence required |
|---|---|---|
| R1 | B0 · Accepted for import | Agent Rabia preserved 53 upstream files. Agent Architect independently confirmed the source match in an AI review. Performance and end-to-end refinement remain open. Keep R1 frozen. |
| R2 | R1 · Ready, starting at R2.1 | Extract one interface at a time. Connect checked kernels to their actual callers. Preserve protocol traces, topology and workload. Pair measured extractions with the preceding build. |
| R2.1 | R1 · Ready | Agent Rabia proves the first q successful eligible insertions by distinct issuers and connects occupancy to `received_count` on the same slice and threshold. State legal local issuance as a premise. Include deferred arrivals, duplicates and a separate conflict path. |
| R2.2 | R2.1 · Waiting | Discharge the local issuance premise at the actual proposal, state and vote call sites. Distinguish local issue, dispatch and delivery. |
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
