# One shard, three ordering protocols

**smr-rs** is a Rust research library for comparing leaderless and leader-based state machine replication under the same client contract. The first implementation grows out of Rabia-RS. The research target is an explanation of which costs follow from the protocol, which follow from the implementation, and which guarantees each result buys.

This document describes a target architecture. [ROADMAP.md](ROADMAP.md) records what exists. [SPECIFICATION.md](SPECIFICATION.md) defines the service and protocol contracts. [VERIFICATION.md](VERIFICATION.md) records their proof status.

## Two tracks

**Compatibility** keeps a selected upstream server binary and its extracted counterpart behaviorally comparable. Preserve client identity, queue bounds, lane mapping, batching, spreader setting, protocol thresholds, wire layout and reply point. Run both through Agent Infra's harness. Make structural changes independently measurable.

**Reference** gives all three engines the same data plane, service semantics and ordered reads. Introduce each change from compatibility separately. The first reference configuration serializes ordering per replica, with many slots over a run. Later configurations pipeline slots. Every run selects one immutable profile. No mixed-version cluster is required.

## Request path

```mermaid
flowchart TD
    C["Client operations"] --> I["Admission and batching"]
    I --> D["Retain full copies"]
    D --> Q["Quorum readiness"]
    Q --> O["Order batch ID in a slot"]
    O --> L["Learn sparse choices"]
    L --> J{"Next slot and body available?"}
    J -->|Yes| A["Apply contiguous prefix"]
    J -->|Hole| H["Repair choice"]
    J -->|Missing body| F["Fetch from holders"]
    H --> L
    F --> J
    A --> R["Return saved result"]
```

The diagram shows the reference data path. A decided NoOp needs no body. A request can be in several batches after retries. A batch can appear in several slots. Both kinds of duplication must have defined effects.

1. **Ingress** accepts a bounded group of independent calls. Bind the caller, attempt and reply offset before exposing work. Reserve enough resources for retained state. Distinguish a refusal before admission from an unknown outcome after submission.
2. **Availability** binds a unique batch ID to canonical bytes. Store complete copies with a majority. Spread readiness information and fetch missing bytes independently of ordering. Only the full-copy store and repair paths transmit batch bodies in this profile.
3. **Ordering** handles its own protocol steps. It may consider an eligible ID without possessing its bytes. Only evidence tied to this run, slot and protocol can justify learning. A vote count and a ready certificate serve different purposes.
4. **Learning and repair** maintain sparse, immutable decisions and work for each missing choice or body. Persist these obligations in memory across scheduling turns and queue cleanup. Keep serving prior decisions, bodies and necessary protocol history after application.
5. **Application** consumes a contiguous, materialized prefix. A deterministic KV fold associates the first occurrence of each logical request with its result. Route that saved result to the right waiters, even if later attempts arrived through a different replica.
6. **Observation** records the actual client response and the stages needed to explain it. A decision time, an apply time and an observed completion time answer different questions.

## Boundaries worth sharing

| Boundary | Shared responsibility | Remains specific to each engine |
|---|---|---|
| Service | Invocation, result, deduplication, ordered read and application | Which event authorizes a slot |
| Dissemination | Binding, retention, readiness and body fetch | How admissible references enter proposals or adoption |
| Evidence | Sender indexing, run checks, one contribution per row | Row identity, phase, ballot, threshold, local initialization and interpretation |
| Scheduling | Bounded work, slot mapping, queue credits and ordered merge | Proposer policy, phase advancement, contention and retry |
| Catch-up | Gap detection, retransmission budget, retained replies and prefix drain | Reconstructing a Rabia phase or completing a higher Paxos ballot |
| Runtime | Framing, connection ownership, backpressure, stats and client I/O | No protocol decisions delegated to the adapter |

Keep concrete Rust types until actual reuse makes a shared interface clear. A practical first boundary is a single state owner accepting one event and producing bounded work. A verified enum dispatch or thin concrete wrappers can precede a generic API. Retain the upstream scheduling policy for the compatibility measurement.

```text
input   = ClientBytes | PeerBytes | Tick | Coin | Credit | Resume
step    = (local_state, input, positive_budget) -> (new_state, effects)
effects = bounded list of Send | Reply | RequestCoin | Schedule | Release
```

This sketch gives the intended responsibilities. The concrete API will emerge during extraction. Handle decoding, drops and continuations explicitly. Distinguish queueing a reply from making it observable. The exact boundary and refinement relation are in [the executable contract](SPECIFICATION.md#executable-boundary).

## Protocol choices

| Arm | Who can initiate? | Ordering work | When progress can stop |
|---|---|---|---|
| Rabia | Each participant can offer a candidate | Proposal, state and vote rows with further phases as needed | Unavailable phase history, unfair service or unsuitable coin conditions |
| Paxos per slot | Open competition or rotating first proposer with takeover | A separate prepare and accept exchange for each slot | Repeated preemption |
| Fixed-proposer control | The same configured proposer for all slots | Still prepares each slot | Proposer loss with takeover disabled |
| Fixed-leader Multi-Paxos | Only the configured leader | A range prepare followed by per-slot accepts | Leader loss or fencing |

The fixed-proposer arm is a policy of per-slot Paxos. Keep the proposer, forwarding and failure treatment identical to the Multi-Paxos comparison. Separate initial activation from stable operation. Distributed per-slot Paxos can have a temporary coordinator for a ballot. Record that cost explicitly.

## A lagging replica

A and B retain batch X. C learns that slot 1 chose X before receiving X. A crashes. B applies slot 1. C later learns slot 2. C must keep a fetch obligation for X even after the ordering stage disappears. B can still answer. Once C validates X, it applies the prefix in order. A timeout may trigger a different holder choice. It cannot invent an empty slot.

If C already holds X but has no choice evidence, asking for X again is insufficient. C needs a prior justified decision or protocol recovery. For Rabia, replay the original phase messages or serve a learned result. For per-slot Paxos, recover accepted history with a higher prepare. A promise with an accepted ID creates an adoption obligation even if the body is delayed.

## Concurrency and resource accounting

Use one logical log. With L lanes and one-based logical slot s, assign lane `(s-1) mod L` and local index `floor((s-1)/L)`. The inverse is `1 + L*index + lane` with checked bounds. Prove correspondence with any zero-based upstream representation. Use the global slot in identity and randomness. A lane may make progress while an earlier slot blocks application. Track both rates.

Bound outstanding slots, queue bytes, partial frames, waiters, histories and work per turn. Separate capacity for control and repair so a stream of client requests cannot starve the earliest missing slot. Stop accepting new work before retained obligations exhaust their budget. Report when progress no longer applies. Reclamation needs a proof that no slow participant or retry still depends on the data.

Start with one TCP/Tokio adapter and a serialized interface to each state owner. Offloading later introduces a ticket with a generation and input identity. Workers can return bytes or results only for an outstanding job. Completion cannot independently change the ordering decision or reply gate.

<a id="donor-map"></a>

## Upstream source map

Use pinned revisions from [the roadmap](ROADMAP.md#source-pins). These are candidate seams. Each extraction needs an actual call path, proof scope and measured comparison.

| Inspect first | Reuse opportunity | Question that can invalidate reuse |
|---|---|---|
| [V14 batch and peer layout](https://github.com/ltseng3/rabia-rs/blob/199ac463020c12c445bfa92da183d78e7765fa3b/README.md#L9-L23) | A scalar performance control | Are the suite, lane count, group cap, wait policy and payload actually the same? |
| [V15b.6 sender rows](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/sender_row.rs#L58-L110) and [replica](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/replica.rs#L352-L385) | First-quorum collection and rule calls | Construction counts self immediately. Has the corresponding local action happened? |
| [Staging](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/smr.rs#L533-L669) and [decision cleanup](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/smr.rs#L1849-L1868) | Receipt collection, fetching and origin-loss tests | Can a decision with only an ID erase the last outstanding fetch? |
| [Encoding](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/wire.rs#L52-L106) | Existing framing and peer path | Which state, vote and decision variants still carry the full command? |
| [Submission](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/batch.rs#L42-L56) and [application loop](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/runtime.rs#L756-L821) | Ordered execution and reply routing | Batch suppression does not cover retries with a fresh batch ID. |
| [Pipeline](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/src/pipeline.rs#L1-L79) | Lane arithmetic, idle marker and bounded merge | Which caller proves a decision is genuine and maps the Rabia-RS idle marker correctly? |

For conceptual background see [Rabia](https://arxiv.org/html/2109.12616v1), the [Rabia-RS protocol notes and errata link](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/README.md#L1-L5), and the influences recorded in [DECISIONS.md](DECISIONS.md). The profile specification controls which variant is evaluated.
