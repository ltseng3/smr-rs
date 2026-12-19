# Trusted base and environment contracts

**Status** — this is a proposed boundary inventory. No adapter, proof stack or production path has been audited in this repository. A future claim must list the entries it uses, their concrete implementations and the evidence for conformance. The goal is a small boundary whose violations a reader can understand.

A trusted component can invalidate a proof's application to the running system. A model assumption restricts which environments the claim covers. Fairness affects a progress claim. A bad benchmark can invalidate a performance conclusion even if every protocol proof holds. Keep these categories separate.

## Safety boundary

| ID | Dependency or assumption | Minimum property used | Consequence if false |
|---|---|---|---|
| T01 | Verus, its translation, vstd specifications and the configured SMT solver | The checked implications hold for the modeled Rust subset and selected dependencies. | An invalid proof can pass. |
| T02 | Rust compiler, build system, library implementations, platform and hardware | Erasure, compilation, arithmetic, memory and synchronization implement the checked program and used contracts. | Verified source may diverge from the binary. |
| T03 | Process configuration and isolation | One authorized identity per process, compatible membership and run, no identity reuse after volatile loss. At most f permanent crashes. | A fresh process could impersonate an old voter or forget an obligation. |
| T04 | Thin transport adapter and peer binding | Receives attributed to a peer derive from a complete compatible earlier send by that peer. Preserve the bytes at the selected boundary and distinguish connection generations. | Forged, spliced or misattributed receipts could fabricate a quorum. |
| T05 | Host dispatch and buffer ownership where unverified | Deliver only actual input records. Serialize each logical state owner or implement its proved synchronization. Complete only issued operations. Prevent mutation of retained shared bytes. | Reentrant updates, stale completion or aliasing can invalidate state and byte correspondence. |
| T06 | Client and response boundary | Clients bind one ID to one operation in one session. Invocation precedes submission. Observations correspond to complete matching responses at the declared endpoint. | An ambiguous retry or misrouted reply breaks the history interpretation. |
| T07 | Common-bit interface if external | The same run, global slot and phase receive a consistent bit wherever this is required by the selected Rabia model. | The implementation can execute steps outside that model. No randomness quality follows. |

These are candidate obligations. If a property such as common-bit consistency is proved in Rust, remove that part of the external assumption for the affected profile. Retain versioned evidence for the old boundary.

## What the adapter can promise

Use one TCP/Tokio path on a controlled network. The crash-only model excludes impersonation and arbitrary packet fabrication by an adversary. TCP alone does not authenticate a replica. Explain precisely how deployment, endpoint assignment and the run handshake realize the sender assumption. A self-declared member ID in a payload is insufficient evidence.

| Crossing | Required observation | Executable responsibility |
|---|---|---|
| Ingress | Connection identity, generation and bytes delivered | Bound lengths before allocation, validate tags and run, reject malformed or incomplete input, preserve framing across partial reads. |
| Peer send | Actual immutable bytes offered to a specific destination and their originating local action | Bind the message to the correct instance. Track queue handoff and send separately. Handle partial writes and reconnects. |
| Peer receive | Compatible earlier send with identical modeled content | Validate sender membership and eligibility. Count distinct identities. Reject stale traffic. |
| Client reply | Complete matching frame exposed to the client | Preserve result, ID and offset. A local enqueue or successful socket write alone does not establish client receipt. |
| Work completion | Issued ticket, generation and actual result | Reject stale completions. Maintain credits and continuation ownership through cancellation. |

A message may be lost, delayed or replayed. The protocol must tolerate these cases. No safety premise guarantees a successful exchange, eventual timeout, exactly-once delivery, FIFO order across connections, complete group responses or trustworthy application-level claims from decoded data.

### Two claim boundaries

- **Typed-message milestone.** If an unchecked adapter converts bytes into typed events, inventory the entire conversion, input validation and output mapping as trusted. Limit the theorem to the typed trace. Show the concrete gap in V08–V10.
- **Byte-boundary target.** Verify parsing, construction and the correspondence of actual accepted bytes and observable effects, including partial I/O. Leave only the enumerated transport, deployment, runtime and client assumptions. Describe precisely which socket and host calls remain outside Verus. Scope the claim to traces that satisfy those obligations.

T04 supplies provenance at the transport boundary only. V08 must show that actual emitted bytes encode a legal action and that the receiver interprets them correctly. V09 links those two local simulations through the transport record. For instance, T04 can establish that B sent bytes to C. The proof still needs to show B retained X before acknowledging it and C counted that acknowledgment in exactly the row for X.

Protocol validity, quorum arithmetic, ballot adoption, choice evidence, retained-custody transitions, prefix correctness and reply eligibility belong inside the proof. A host callback named `decided` or `ready` is no justification for trusting its argument.

## Progress assumptions

| ID | Premise | Where it matters |
|---|---|---|
| L01 | Enough correct replicas retain required state. Local actions receive fair turns, including replay and repair. | Completion of demanded work |
| L02 | Repeated service and transmission for each needed item eventually permit a request and response to get through. | Catch-up and readiness |
| L03 | Capacity, credits and history remain sufficient for the stated interval. Admission leaves room for repair. | Avoiding starvation and truncation of a progress claim |
| L04 | A live request path persists, with fair selection among ready candidates. | Individual client completion |
| L05 | Rabia scheduler visibility and coin distribution, or Paxos timing and contention policy, support the specific convergence lemma. | Any probabilistic or eventual slot-termination statement |
| L06 | The configured leader remains live and unfenced for the interval claimed. | Steady fixed-leader progress |

A fixed seed gives reproducible experiments. Record the bit indexing and seed. Random fairness and contention assumptions need reasoned justification separate from the safety boundary. See [progress](VERIFICATION.md#progress).

## Future and experimental boundaries

The [trusted operator assumption](EXPERIMENTS.md#operator-model) applies only to experiment administration. A run record describes what the operator ran. It cannot justify a quorum entry, establish peer identity or prove client-visible behavior. The safety argument still has to account for T03 process identities and T04 sender binding.

Ordered reads need no time lease. A future read shortcut must justify a real-time cut and exclude holes. A disk profile must specify what completion, ordering, torn writes and recovery mean before trusting any storage API. Volatile crash-stop results say nothing about rejoining after state loss. A new offload path must either verify the worker result or add and justify a narrowly stated contract.

Clock synchronization, workload generation, sampling, histograms, CPU counters and host provisioning affect measurements. Keep their error bounds in the [experiment record](EXPERIMENTS.md). Do not use benchmark clocks to establish protocol safety.

## Audit record required for each profile

```text
Entry ID and concrete dependency, version or source hash
Caller -> boundary function -> observable event
Property assumed, reason, scope and affected theorem IDs
What the executable checks, including malformed and stale input
Conformance evidence, negative example and remaining uncertainty
Candidate revision, author, independent reviewer and review date
```

Inspect every unchecked external body, dependency specification, unsafe dependency boundary, generated file, build flag and alternate entry point reachable from the measured binary. Compare the inventory with the prior accepted revision. A new trusted protocol shortcut is a blocking finding. Record explicitly any claim that is conditional on a larger host adapter.
