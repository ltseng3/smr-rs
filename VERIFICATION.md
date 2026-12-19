# Verification ledger

**Present claim** — this repository contains a proposed proof plan. No theorem below has been discharged here. The primary target is safety for the executable service. Termination, recovery under load and performance are separate claims. See [the service contract](SPECIFICATION.md) and [trusted boundary](TRUSTED_BASE.md).

## Levels of evidence

| Label | Required evidence |
|---|---|
| Open | A precise goal with an owner and scope |
| Upstream | A pinned upstream result with its original statement and callers |
| Local | A checked lemma or executable kernel at a local revision with explicit preconditions |
| Composed | A checked chain from actual inputs to the specified observation, with every remaining assumption listed |
| Reviewed | Independent audit of the stated level at that revision. Record whether the reviewer was human or AI. |

Record review separately from proof level. Test coverage, bounded exploration, counts of verified functions and successful solver exits alone do not establish a history theorem.

<a id="donor-evidence"></a>

## Upstream evidence

GitHub reports successful SMT, Coq and Verus jobs for [V14 run 49661565582](https://github.com/ltseng3/rabia-rs/actions/runs/49661565582) and [V15b.6 run 49836520885](https://github.com/ltseng3/rabia-rs/actions/runs/49836520885). The heads match the [source pins](ROADMAP.md#source-pins). These are historical records, with no claim of a fresh rerun here.

Inspect the [V14 workflow](https://github.com/ltseng3/rabia-rs/blob/199ac463020c12c445bfa92da183d78e7765fa3b/.github/workflows/proofs.yml) and [V15b.6 workflow](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/.github/workflows/proofs.yml). Separate model checking, reproduction of earlier proofs, executable verification and testing.

| Upstream proof roots | Useful starting point | Link still required |
|---|---|---|
| `spec/operational.rs`, `spec/value_carrying.rs` | Protocol models | Actual message issuance, row eligibility, variant and executable simulation |
| `src/rules.rs`, `src/sender_row.rs` | Row operations and local rules | Genuine local action, sender identity, correct quorum and transition caller |
| `src/kv.rs`, `spec/ledger_entry.rs`, `spec/batch_apply_entry.rs` | Application and ledger behavior | The TCP path's actual identity, replay and response semantics |
| V15b.6 `src/payload.rs`, `spec/binary_store_entry.rs` | Payload and binary operations | Concrete retention, framing, binding and integration |

The [upstream status](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/README.md#L90-L96) leaves global trace refinement, codec verification, client linearizability and independent review open. A proof of a helper with authentic input as a precondition puts the authenticity obligation at its caller.

## Theorem ledger

These identifiers are proposed statement names. Each row begins **open** for `REF`. Record profile, supported n, source SHA, exact theorem, root, dependencies, evidence path and review when updating it. Track `COMPAT` obligations separately.

| ID | Obligation on reachable states or traces | Primary owner | Status |
|---|---|---|---|
| V01 | Identity, canonical body binding and invocation provenance. Conflicting ID reuse cannot generate two meanings. | Agent Rabia | Open |
| V02 | Readiness implies prior retained copies at q distinct nodes. A required surviving holder preserves the binding. | Agent Rabia | Open |
| V03 | Each counted event has the correct instance, authorized input and distinct sender. Relays have strictly earlier roots. | Each author | Open |
| V04-R | Rabia has one real candidate, unique known values, decision locking, agreement and validity for all phases. | Agent Rabia | Open |
| V04-P | Per-slot issues preserve prior choices. Choices are unique and valid under all eligible proposer policies. | Agent Paxos | Open |
| V04-M | Range activation projects to legitimate per-slot prepares and preserves V04-P. | Agent Paxos | Open |
| V05 | Decisions, relays and repair install only justified choices. Sparse learning never overwrites or fabricates an entry. | Each author | Open |
| V06 | Every applied prefix equals the service fold, including NoOps, repeats, stable first results and ordered reads. | Agent Rabia | Open |
| V07 | Replies preserve invocation, attempt routing, offset, result, real-time order and the active completion gate. | Service author | Open |
| V08 | Concrete steps, actual decoded bytes, effects, credits and continuations simulate the raw system without losing visible I/O. | Each author | Open |
| V09 | Per-node executions and the network contract compose into one global trace with genuine send-before-receive order. | Integrating author | Open |
| V10 | For the named profile, every finite concrete trace has a linearizable client projection under its enumerated safety assumptions. | Integrating author | Open |

## Composition plan

```text
Init(g)                                      => Inv(g)
Inv(g) and RawNext(g, event, g')             => Inv(g')
RawReachable(trace)                          => LegalSparseLog(project(trace))
LegalLogWithInvocationsAndReplies(trace)     => Linearizable(clients(trace))
ConcreteStep and StateMatch and allowed I/O  => finite raw path and StateMatch'
LinkedConcreteNodes and boundary contracts   => exists matching global raw trace
```

Use these as proof goals. Define the raw transition relation independently of the claimed invariant. Prove its reachable instances supply the premises of the log and history lemmas. The final implication must explicitly call the intermediate results.

1. **V01–V05.** Derive all facts from events. An abstract observer can record a choice only once the engine's actual witness exists. Use earlier-event induction for relays. If a learner disappears, the proof of safety can refer to the earlier event even when recovery requires a different operational path.
2. **V06–V07.** Grow a witness as contiguous choices become known abstractly. Append first occurrences in slot and offset order. Preserve pending invocations needed by later results. Prove that a response visible before a subsequent invocation constrains their witness order.
3. **V08.** Match the concrete node, bytes and owned pending work to the model. Begin with direct simulation. If batching or asynchronous completion splits a logical action, track its identity, effects and legal ordering. Account for a partial response followed by disconnect. Exposed I/O must be justified at exposure.
4. **V09–V10.** Relate local traces using compatible send records, preserve each node's order and exclude causal cycles. Include actual client invocations and returns. Compose the engine, log and service proofs for each compiled profile. State which adapter behavior remains trusted.

A proof starting at typed messages ends at the typed boundary until a checked codec or a separately identified trusted contract closes that gap. Mark assumptions about serialization, network identity and client delivery on the public claim.

### Critical engine arguments

**Rabia.** Intersect proposal quorums to rule out two real initial candidates. Induct on phase to preserve the unique real candidate. Intersect state rows to exclude conflicting known votes. A deciding vote quorum intersects any advancing row of that phase, including rows collected earlier. Show that later phases preserve the decision even with lagging participants and prior crashes. Prove the mixed row retains the candidate and the local vote is included before an all-Unknown transition. Verify idle and gap normalization.

**Paxos.** Prove ballot uniqueness, one issue per slot and ballot, promise monotonicity and that accepted records correspond to issues. Use induction over higher ballots and quorum intersection to show that a previously chosen value constrains all later issues. Cover an acceptance quorum with no surviving learner. For Multi-Paxos verify the completeness and snapshot identity of a range response, including previously accepted values. Derive stable issues from that evidence.

## Distinguishing histories

The [benchmark client example](docs/examples/benchmark-client.md) distinguishes identical completion counts from correct return values. Use it to check the scope of a claim about V07 or V10. A client-only replay discharges neither obligation.

Use these early as small witnesses and regression tests. Full simulation campaigns come later.

| ID | History | Required outcome |
|---|---|---|
| W1 | Three replicas, quorum two. One remote sender retransmits twice. Local storage has not occurred. | No readiness. A sender row prefilled with self would be unsound here. |
| W2 | A and B hold X. C learns X for slot 1, then slot 2. A crashes after readiness. B has applied X. | C retains its fetch, recovers from B and applies in order given service. No early response from slot 2. |
| W3 | C has bytes for X and observes a later slot. | No choice of X follows solely from these facts. Repair the missing choice. |
| W4 | Initially x = 5. Put 8 applies and loses its response. A different caller sets x to 9. The first ID retries through another batch. | In `REF` the retry returns 5 and x remains 9. A fresh `COMPAT` submission may execute again. |
| W5 | A Rabia row receives a duplicate, a future phase and a delayed distinct sender. | Only the eligible distinct sender can complete the current row. Preserve needed history. |
| W6 | A Paxos quorum accepts X. All notifications disappear and the proposer stops. A higher ballot sees X without its bytes. | Preserve the adopted choice and repair bytes. |
| W7 | A range prepare response omits the page containing a prior acceptance. | No activation based on an incomplete quorum of maps. |
| W8 | A socket ends after one whole reply and part of another. | Only the first complete observed reply succeeds. Account for the unresolved attempt. |

## Progress

Keep progress arguments separate from finite-trace safety. Label each step as mechanized, mathematical, assumed or observed.

- **Fixed prefix.** Assume surviving replicas, retained state, fair local service, repeated communication that eventually succeeds per item, and credit for repair. For each missing slot obtain a justified learn or prove the engine can complete the slot. Use V02 to find a holder for a real choice. Show repeated fetch and apply extend the prefix by induction. Never assume the missing result itself is eventually supplied.
- **New decisions.** For Rabia specify the common bit, phase advancement, scheduler visibility and how the eligible vote rows depend on the bit. For per-slot Paxos exhibit infinite preemption, then prove progress under a sufficiently long uncontested interval with a live higher proposer. Random backoff needs a separate timing and contention model. Fixed leadership has no failover guarantee.
- **Conditional probability.** If trials continue while unresolved and success within each finite block has conditional probability at least e > 0 after every eligible history, then m failures have probability at most `(1-e)^m` by iterated conditioning. Derive e for the actual scheduler and randomness or leave this premise open. A public fixed seed proves no such bound.
- **Request completion.** Require continuing admission or retry, fair reproposal, eventual useful slots and a live response path. Slot convergence can otherwise produce only NoOps. Distinguish arbitrary fixed-prefix recovery from keeping up with an advancing log. The latter needs workload and service-rate evidence.
- **Bounds.** A finite run can exhaust resources. State exactly where progress relies on remaining capacity. Infinite-execution arguments require an idealized model or a separately justified reclamation mechanism.

## Evidence procedure

Pin source, dependencies, feature flags, compilation target and solver. The V15b.6 [manifest](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/Cargo.toml) and workflow identify Rust 1.99.1, Verus `0.2026.10.18.7d82994` and its vstd revision. Reproduce or document deviations before attributing a difference to a proof change.

Run these illustrative checks in a pinned upstream checkout with its files and toolchain. The foundation revision contains documentation only.

```sh
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo test --locked --release
bash checks/run_smt.sh
verus --no-cheating --crate-type=lib src/sender_row.rs
```

Use the complete applicable workflow for coverage, including other roots, the mutation harness with its configured environment and before/after SMT runs. For each changed property require a positive reachable witness and a well-typed mutation that invalidates the intended conclusion. Examples include counting a duplicate, removing the readiness gate, issuing a different adopted value or returning the last result instead of the first. A parse failure or solver timeout is inconclusive.

Archive raw outputs, exit status, statement text, call path, source hashes, trust delta and replay instructions. The reviewer checks that the measured build reaches the checked source and that disabled paths, adapters and assumptions cannot silently discharge the property.
