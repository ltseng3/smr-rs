# Working on smr-rs

**Build one measurable, verified Rust SMR library through three concrete protocols.** Start with a runnable Rabia-RS extraction. Keep the first working path measurable while changing one mechanism at a time. Each protocol must justify the same externally visible service for a comparison to count.

This is a research repository. At foundation the files describe targets and upstream evidence. Consult the tables below before attributing an implementation, proof or measurement to this repository.

## Where to start

| Question | Authoritative record |
|---|---|
| Which terms should we use? | [Shared glossary](GLOSSARY.md) |
| What task is unblocked and who owns it? | [Roadmap and acceptance criteria](ROADMAP.md) |
| How do calls, bytes and evidence move through the system? | [Architecture and upstream source map](ARCHITECTURE.md) |
| What behavior is allowed? | [Specification and profile definitions](SPECIFICATION.md) |
| Which claims have machine evidence? | [Verification ledger](VERIFICATION.md) |
| What can the proof assume? | [Trusted base](TRUSTED_BASE.md) |
| Why this design and what is still open? | [Decision record](DECISIONS.md) |
| How do we measure a change? | [Experiment protocol and results register](EXPERIMENTS.md) |

Use the [glossary](GLOSSARY.md) in handoffs and reviews. When introducing a shared term, define it there in the same change, cite its source or label the project convention, and map existing field names. Preserve archived evidence.

Read the roadmap row, the relevant contract and its open decisions first. Treat a disagreement between code, tests and specification as a finding. Show a minimal distinguishing history and identify which claim would change. Preserve the existing behavior in the compatibility profile until the difference is resolved.

## People and agents

The researcher directs the work and chooses scientific claims. The architecture advisor prepares assignments, reviews cross-component assumptions and reconciles evidence. Each component author owns **executable Rust, its specification, Verus proofs, tests and performance consequences**. Keep a fresh reviewer for the resulting claim.

| Owner | Responsibility | Next review point |
|---|---|---|
| Agent Rabia | Rabia extraction, library boundaries, application, dissemination, recovery and their proofs | [R2.1](ROADMAP.md#phase-1) |
| Agent Infra | Reusable client, experiment runner, run records, analysis and measurement validity | [I1.2](ROADMAP.md#phase-0) in parallel with R2.1 |
| Agent Paxos | Per-slot Paxos, proposer policies and fixed-leader Multi-Paxos, including recovery and proofs | [P1](ROADMAP.md#phase-2) |
| Independent reviewer | Inspect the frozen candidate without editing it. Reconstruct a claim, challenge assumptions and report defects | At each material proof or experiment boundary |

## Experiment responsibilities

The principal investigator (PI) runs CloudLab commands. Agents prepare commands and validate them offline. Follow [D11](DECISIONS.md#d11--reproducible-experiments-with-trusted-operators--accepted) and the [operator model](EXPERIMENTS.md#operator-model) even when a pinned code revision contains earlier instructions. Keep source and build records, check the measurements and retain failed trials. Omit deployment audits and binary equality checks. Keep source import and Verus evidence requirements in force.

## Working agreement

1. Record the task ID, base SHA, profile, allowed paths, expected outcome and a failure case. Read applicable local instructions. Use separate branches or worktrees for concurrent edits. Assign a single writer to shared files per change.
2. Agent Rabia coordinates root Rust manifests, proof roots and core interfaces during extraction. Agent Infra owns experiment tooling and the result register. Agree on process arguments, readiness, counters and result fields at the boundary. Send proposed shared changes with a small producer and consumer example. Avoid conflicting rewrites of these documents.
3. Preserve the pinned upstream trees. Record upstream SHA, path, blob identity, authorship, permissions, local destination and semantic edits for imported material. Keep reference proofs and source locks intact. Never copy private host inventories, keys or reservation credentials into this repository.
4. Keep one scientific change per comparison. Separate relocation, behavior changes, optimizations and measurement changes. Preserve a working control. Make a new profile when wire identity, client semantics, fault model or completion guarantees differ.
5. Bring changes to the service contract, thresholds, coin, recovery guarantees, refinement, trusted assumptions or primary experimental endpoints to the researcher with evidence and a recommendation. Continue independent work. Routine implementation details belong to the author.
6. Update the relevant ledger with the change. Pin evidence to the tree tested. Integration changes require repeating affected checks. Do not claim an unavailable tool passed, publish unreviewed results or allocate cluster resources without authorization.

## Engineering and proof rules

- Prefer safe, bounded Rust with explicit ownership, checked arithmetic and deterministic local transitions. Specify what happens when a queue, counter or history fills. Keep release and verification behavior aligned across feature flags, overflow handling and dependencies.
- Check the functions the executable actually calls. Trace imports, macros, build flags and call sites to the Verus root. A second implementation or an abstract model needs a proved connection.
- Keep raw transitions independent of desired invariants. Prove initialization, step preservation, evidence provenance and caller preconditions. Never discharge protocol logic with `assume`, `admit`, unchecked external bodies, disabled verification or an unreachable success path. Record boundary contracts in [TRUSTED_BASE.md](TRUSTED_BASE.md).
- Preserve positive witnesses and negative controls. A broken threshold, duplicate sender or wrong reply must still type-check and fail the intended proof. Classify timeouts, solver resource failures, type errors and genuine counterexamples separately.
- For a Rust change, use the pinned toolchain, committed lockfile, formatting, Clippy with warnings denied and locked debug and release tests. Run affected Verus roots with `--no-cheating`. When reusing upstream code, preserve the applicable before/after SMT checks and mutation suite. See [the evidence procedure](VERIFICATION.md#evidence-procedure) for scope. These are targets until the corresponding tooling lands.
- Keep the early experiment path small. A performance claim requires a matched run and raw artifacts. Mark an unmeasured change explicitly. A functional smoke test establishes no throughput claim.

## Handoff for a human or a new agent

```text
Task, owner, profile, base, candidate, diff and owned paths
Claim and failure case, plus any contract decision needed
Upstream provenance and changes to behavior or assumptions
Executable caller -> checked root -> statement -> remaining gap
Commands, versions, exit status, raw logs, witnesses and mutations
Control, trial IDs, effects and uncertainty, or reason unmeasured
Open risks, review requested and next unblocked task
```

The reviewer starts with the claim, the diff and the raw evidence. Trace one successful operation and one adversarial schedule, check the scope of every assumption and report **accept**, **revise** or **blocked** with specific reasons. Record AI review and human review distinctly. An author cannot independently review their own change.
