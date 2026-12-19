# Research decisions

The question for this project is which differences between leaderless and leader-based SMR survive when the service contract, resource budget and data path are held fixed, and what it costs to justify each optimization on executable Rust.

**Accepted** records project direction. **Working default** records a concrete, revisable choice for the next experiment. **Open** identifies a question whose outcome must be recorded before the affected claim. A decision is neither proof evidence nor a measured result. The initial entries date to 2026-12-19.

## D01 · Rabia first · Accepted

Extract a working Rabia implementation and measure it before and after each structural change. Earlier Paxos-first planning would have delayed the first comparison with the existing system. Preserve the original Rabia-RS transaction boundaries, failure behavior and wire semantics in the first control. A reusable component earns its interface through a second concrete user. Avoid imposing an async consensus trait or a generic proof framework up front.

**Revisit** if the selected upstream execution path cannot be built, redistributed or accounted for in the proof. Preserve the reason and a runnable alternative.

## D02 · One log and four comparison arms · Accepted

One shard has one service history. Parallel lanes map into that history. Compare Rabia, per-slot Paxos with distributed initiation, the same Paxos with a fixed first proposer, and fixed-leader Multi-Paxos. The extra control separates the effect of concentrating proposals from amortizing prepare. Hold forwarding policy, readiness, application, workload and resources constant where the comparison requires it. Count unavoidable differences.

Static membership, crash-stop replicas and no leader election bound the first study. A fixed leader's loss can stop progress. Include real range preparation and report its cost separately. Do not infer general availability from the stable-leader results.

## D03 · Thin network contract · Accepted

Reuse a single existing TCP/Tokio path. RPC describes an interaction pattern and can run over TCP. Requests, replies, relays and asynchronous broadcasts need explicit correlation and framing, but the research questions require no custom RPC stack. Keep UDP, RDMA and alternative network stacks outside the initial study. Specify the adapter obligations in [TRUSTED_BASE.md](TRUSTED_BASE.md). Treat a change in trusted parsing or queue semantics as a change in the claim.

## D04 · Separate availability from ordering · Accepted direction

Borrow the spreader idea from [Racos, SoCC 2024](https://doi.org/10.1145/3698038.3698511). Use full copies, immutable bindings and quorum retention. A normal ordering round carries a reference and the required control evidence. A replica may learn before bytes arrive. Preserve both the obligation to fetch and the surviving holders' obligation to serve. Erasure coding and alternative early-decision thresholds remain outside scope. This design needs its own proofs.

**Cost to measure** includes the readiness wait, bytes sent to holders, retention, repair and the possible lag between learning and application. A matched path and a protocol's best native path answer different questions.

## D05 · Identity and retry · Working default

Use the stateless client contract for compatibility with Rabia-RS. A fresh submission may execute again. For the shared reference profile, use stable logical request IDs and saved original results across attempts. Rebatching can change a batch identity without changing a request. Benchmark the semantic transition separately. If the workload has no retries, disclose both profiles anyway.

**Open before R3** — confirm the session contract, bounded result retention and how the client represents an indeterminate outcome. A protocol unable to implement this profile can participate in a separately identified stateless comparison.

## D06 · Baseline and bounds · Working default

Use a V15b.6 scalar path as the first extraction candidate and V14 as an additional historical performance control. Agent Rabia and Agent Infra jointly select a reproducible baseline configuration during R0/I0. V14 is a reasonable fallback if that yields a cleaner first controlled comparison. Never assign historical aggregates to a specific configuration by guessing.

Start the shared reference profile with three replicas, majority two, one active ordering slot, several sequential slots, ordered scalar KV operations, bounded volatile state and no reclamation during the run. Keep the optimizations of the pinned upstream revision in the compatibility track. Compare concurrency and binary payloads as separate dimensions. A one-slot reference is useful for proof and diagnosis, while the compatibility run measures extraction overhead at its original concurrency.

## D07 · Executable verification and ownership · Accepted

Use Verus on the actual Rust path. The author develops code, proofs and tests together. Independent review challenges the statements, their use and the environment contracts. Target a client-history theorem under a small enumerated trusted boundary. Use direct simulation first. Consider the correspondence and grouping techniques discussed in [ReFlex](https://arxiv.org/pdf/2612.17672) when an operation spans executable steps. An additional ghost log must solve an identified correspondence problem. No external proof package is assumed available.

## D08 · Measure from the first extraction · Accepted

Agent Infra works alongside Agent Rabia from Phase 0. Prioritize a shared client, controlled full-system trials, raw results and comparable historical records. Retain existing regression, proof and smoke checks. Defer a new simulator, broad fault campaign and component benchmark suite to Phase 5. Basic catch-up behavior belongs in the initial protocols. Record regressions even when stronger guarantees justify them.

## D09 · Later experiments · Accepted scope

Study batching, scheduling, bounded pipelines and shared payloads first. [Dragonboat's worker organization](https://github.com/lni/dragonboat/blob/076c7f6497dcc18880aed6323246d5079661942c/engine.go#L128-L219) motivates testing ready-work scheduling within one shard. Treat Dragonboat throughput with a different client as external context. Ordered reads are the common control. Quorum reads, durable writes and worker offload need separate profiles. Clock leases, crash-restart, elections and reconfiguration require future decisions. No baseline safety argument may depend on time.

## D10 · Progress and probability · Open

Before stating a probability bound, specify exactly when a scheduler observes a Rabia coin or a contending Paxos timeout. The benchmark seed supplies replayability. It cannot justify independence. Determine whether the conditional trial bound in [the progress plan](VERIFICATION.md#progress) holds for the implemented policy. Publish the strongest supported conditional result and all remaining premises.

## D11 · Reproducible experiments with trusted operators · Accepted

**2026-12-19 · PI decision.** For all experimental profiles, assume a cooperative operator runs the documented build and commands in a controlled environment. A second lab needs enough information to repeat the workload and interpret the results. Requiring remote file checks and byte-identical rebuilds would add work and could exclude ordinary build variation from E0.

This decision refines D08 and supersedes the deployment integrity requirements in earlier experiment instructions and the I1.1 review, including the within-trial binary check. Follow the [operator model](EXPERIMENTS.md#operator-model) when reviewing a trial. Preserve source revisions, configuration, trial identities, raw observations and failures. Existing hashes may remain as metadata. Reviewers still check whether the records support the comparison.

**Scope.** Source import provenance, lockfiles, proof evidence, T01–T07 and all service theorem obligations remain unchanged. Recheck the offline measurement and pairing cases before the pilot. No service proof rerun is required for this documentation change.

## Changing a decision

Append a dated entry naming the superseded ID, alternatives compared, rationale, affected profiles and theorem IDs, evidence to rerun and who made the decision. Preserve earlier decisions so a reader can reconstruct what an archived experiment meant. Record prospective experimental changes before collecting the trials used to evaluate them.
