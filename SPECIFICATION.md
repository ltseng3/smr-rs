# Service, ordering and executable contracts

This is a design specification for a crash-stop research system. It fixes the observable behavior to be justified. Conformance of the upstream implementation is open. Mathematical sequences use zero-based offsets. Logical slot numbers start at 1. Ranges written `1..p` include both endpoints and are empty at p = 0.

## Profiles

| Profile | Client and reply contract | Ordering and transport | Purpose |
|---|---|---|---|
| `COMPAT` | A submission is fresh. An operation is identified by batch and offset. A repeated transmission of the same internal batch cannot reapply it. A new submission after an unknown outcome may execute again. | Preserve the exact chosen upstream configuration, including full-command messages, lane count and spreader setting. | Measure extraction cost against that specific baseline. |
| `REF` | One stable logical ID per invocation. Attempts can move across connections, batches and replicas. Return the original result. All reads enter the log. | Quorum-retained full copies, ID-only ordering, one logical log, bounded volatile history. | Shared target for all engines. |

Every result names a profile, engine, proposer policy, configuration and commit. Give intermediate changes separate labels and specify their deltas. Never extend a theorem to other profiles by analogy. The rest of this document specifies `REF`. An unresolved choice is identified in [DECISIONS.md](DECISIONS.md).

## Model

- A run fixes cluster identity, schema, engine, membership, roles, limits and profile. A replica has exactly one identity in that run. Use a fresh run when starting over. Reject frames from another run or incompatible configuration.
- Let M be the set of replicas, `n = 2f + 1`, `q = f + 1`. Start at n = 3, f = 1. For any two quorums Q and Q', their intersection has at least `2q - n = 1` member. A proof limited to three replicas stays labeled as such.
- At most f replicas permanently stop. They take no further local steps. A paused replica may resume with all state intact. Previously emitted traffic may arrive after a crash. There is no restart after state loss, Byzantine behavior, membership change or leader election.
- A genuine compatible send precedes every peer delivery used by the protocol. Traffic may be dropped, duplicated, delayed and reordered across the modeled network. A sender cannot be counted by connection count. No clock, delivery or random fairness premise belongs in safety.
- Abstract indices are naturals. Implementations bound the slot horizon H, ballot and phase counters, identifiers, queue credits, history and bytes. Check arithmetic before state change. On exhaustion refuse additional work or report a stopped run. No wrapping, silent loss of retained obligations or reuse of IDs.

### Names and state

```text
rid    = (client, session, sequence) within a run
bid    = (run, origin, incarnation, batch_sequence)
op     = Get(u32) | Put(u32, u64) | Delete(u32)
req    = (rid, op)
body   = nonempty bounded ordered sequence of req
value  = NoOp | Data(bid)
ballot = (counter, proposer) ordered lexicographically
```

A client binds one rid to one operation. A new logical invocation gets a fresh rid. A retry preserves it. A genuine invocation precedes admission. Reject a detected inconsistent binding. The well-formed client premise is explicit in [TRUSTED_BASE.md](TRUSTED_BASE.md). A batch is a transport and ordering unit. Its members are separate logical calls with separate reply offsets.

A global trace starts with empty KV, bindings, pending calls, protocol histories, decisions, messages, results and prefix 0. Roles, membership and limits come from configuration. Per-slot promises and previously accepted pairs start absent unless a separately justified prefix is supplied. No node is initially leader-active. Track the history of actual emits even if the network loses the message.

A raw step is a client invocation or observation, a local transition, a network event or a crash. Local state includes admission and reply routes, retained bodies, outstanding work, engine rows, learned slots, applied prefix, KV, first results and I/O continuations. Define raw transitions by executable checks and prior events. Derive global predicates such as `Chosen` from evidence. They are never inputs supplied by a network peer.

## Sequential service

For any operation, return the prior optional mapping for its key. Get leaves KV unchanged. Put overwrites the key. Delete removes it. Missing differs from zero. The abstract service contains KV and a map `Done[rid] = (op, result)`.

```text
apply(req):
    if Done contains req.rid:
        check Done[req.rid].op == req.op
        return Done[req.rid].result without changing state
    result = KV.lookup(req.key)
    perform req.op on KV
    Done[req.rid] = (req.op, result)
    return result
```

Retries of a Get return its original observation. A client requiring a new read uses a fresh ID. Admit a group only under a defined capacity policy. Refusal of an attempt does not cancel an earlier attempt. A disconnect or timeout can leave an operation pending. Record partial group replies per offset and classify the suffix explicitly.

## Availability

Let `Bind[b]` denote the one immutable canonical body associated with b. The executable must establish binding through fresh origin allocation, exact validation and provenance. An allocation address or a digest alone cannot define semantic equality.

1. An origin accepts a valid group, installs waiters and retains exact bytes before acknowledging its own copy. Fan out `Store(b, bytes)`. A receiver validates the run, sender, limits, decoding and binding. A consistent duplicate is idempotent. A conflict fails closed.
2. `Stored(i,b)` can be emitted only after replica i has retained the complete binding. Count distinct eligible holders for precisely b. Count self only with the corresponding local event.
3. `Ready(b)` requires earlier storage by a set of at least q distinct holders of that binding. A node may relay readiness only with a prior justified root. The witness can be ghost history under the trusted sender model. A bitmap alone is insufficient.
4. A fresh real proposal requires readiness. Every adoption, replay or decision relay preserves the root. Normal proposals, state, votes, acceptances, decisions and catch-up metadata carry IDs and control evidence. Full bytes travel via Store or a validated body response. Ordering may advance before local materialization.
5. Correct holders retain and serve the body through the run, including after application. A node missing a required binding retains a retry obligation and rotates across potential holders. An origin crash after dissemination cannot make it the only source. If readiness never became visible, a valid surviving holder can re-spread the exact binding and collect fresh acknowledgments. A request lost before any correct holder retains it needs client retry.

At most f of q holders can stop. Thus at least one correct holder remains for each ready binding. This counting argument guarantees a source. Delivery additionally requires progress assumptions.

## Ordering evidence

A row is keyed by run, engine, slot, stage and the applicable phase or ballot. Add a sender at most once per row. Only eligible messages contribute. Never mix phases, slots, ballots or runs. A local contribution has the same event requirements as a remote one. A timeout schedules legal work. It cannot authorize a decision, an acceptance or a fallback value.

### Rabia

Use the value-carrying variant with references to immutable ready batches. Each sender has one initial proposal per global slot. It offers `Data(b)` or an explicit gap proposal when the configured idle policy permits a demanded slot to be filled. Define demand and the idle rule in the run manifest. The reference target allows a gap for a requested slot with no eligible local batch. A missing response never counts as a gap proposal.

Freeze exactly the first q eligible distinct senders at each proposal, state and vote row, including the local contribution. Keep the internal state `Empty`, the vote `Unknown`, a known vote for Empty, the gap proposal, a decided NoOp and an absent slot distinct.

| Completed row | Local transition |
|---|---|
| Proposals | If all q propose the same real b, issue `State(0, Data(b))`. Otherwise issue `State(0, Empty)`. |
| States at phase r | If all q equal v, issue `Vote(r, Known(v))`. Otherwise issue `Vote(r, Unknown)` and retain the unique real candidate in the mixed row. |
| Votes at r, all q known for v | Decide v. Map decided Empty to NoOp. |
| Votes at r, some known for v and the rest Unknown | Issue `State(r+1, v)`. |
| Votes at r, all Unknown | Use the common bit for (run, global slot, r). Issue the retained candidate on 1 and Empty on 0. |

The all-Unknown branch includes the local Unknown vote and therefore requires its mixed-state candidate. Conflicting real candidates or conflicting known values are invariant failures. Do not pick one by arrival order. Prove their exclusion. Bits agree by index in a run. Safety must tolerate every permitted bit sequence.

Record a decision witness from an actual complete vote row. A node may also learn from an earlier justified decision. Re-emit only prior messages for a historical instance. Serve the decision once learned. A lagging participant must be able to recover earlier phase information from peers or learn a rooted outcome. It cannot restart the same slot with a fresh proposal. Prove correspondence separately if the upstream implementation encodes idle as an ordinary reserved command and normalizes it later.

### Per-slot Paxos

Each slot has a monotone optional promise and a highest accepted pair. A ballot identifies one proposer. That proposer can issue at most one value for that slot and ballot. Use a distinct higher ballot for a new attempt. Bind each promise response to the acceptor's actual state at its promise event.

```text
Prepare(s,b):
    reject if b < promise[s]
    promise[s] = b
    send Promise(s,b,accepted[s])

Issue(s,b):
    freeze q compatible promises from different acceptors
    if any report acceptance, adopt the value at the greatest reported ballot
    otherwise select a fresh ready ID or a permitted NoOp
    bind this issue once and send Accept(s,b,value)

Accept(s,b,v):
    reject if b < promise[s] or same ballot already accepted another value
    promise[s] = b
    accepted[s] = (b,v)
    send Accepted(s,b,v)
```

A fresh NoOp is permitted only for a demanded slot with no eligible local batch and no value to adopt. An absent promise compares below every ballot. Equal-ballot duplicates cannot change an issued value. A quorum of genuine matching acceptances constitutes choice even if every notification is lost. A learner uses corresponding evidence or a rooted relay. A single accepted pair, a prepare quorum or a higher observed slot does not establish choice.

Use open competition or a rotating first proposer with takeover. Recover a hole by learning an existing choice or completing a higher ballot. Never substitute another value because the adopted bytes are missing. For the fixed-proposer control, disable takeover, retain prepare for every slot and label the reduced progress guarantee.

### Fixed-leader Multi-Paxos

Only the configured leader activates. Its prepare covers a declared finite slot domain `1..H`. Each acceptor checks the entire domain for conflicts, raises its promises atomically for that range and captures a consistent view of previously accepted pairs. A partial transfer must identify ballot, range, source, snapshot generation and completion. Missing pages do not denote empty history.

Freeze q complete compatible maps before activation. For each slot use the same highest-accepted rule as per-slot Paxos. Bind each fresh issue once. Reuse the acceptance rule with effective promises including the range promise. Higher promises fence old accepts. A known preemption stops stale issuance. Prove range preparation projects to a legal prepare for every covered slot, including slots with prior acceptances. Keep activation evidence through the run. There is no replacement leader.

## From choice to a client history

A choice is a sparse fact. Let `Chosen[s]` be the unique value justified by engine evidence, once agreement is proved. A decision relay must trace through strictly earlier sends to such evidence. `Learned[i,s]` implies that choice. Duplicate learns agree. A conflicting installation must never silently overwrite an earlier entry.

```text
expand(NoOp)    = []
expand(Data(b)) = Bind[b]
History(p)      = concatenate expand(Chosen[s]) for s in 1..p
State(p)        = fold apply over History(p) starting from empty
```

For each replica i, `applied[i] = p` requires all slots through p learned, all necessary bytes validated, and its abstract KV and result map equal to `State(p)`. Never skip a hole. Repeated batches still occupy their slots. A NoOp consumes a slot without generating a client result. A success must match an invoked operation, the correct first result and the correct destination. A replica can expose it only after local application through that occurrence.

**Safety target.** For each finite executable trace under the listed safety assumptions, the projected logical client history admits a legal sequential history after completing some outstanding operations and dropping the remaining pending ones. Preserve completed results and the order of every pair for which the first response precedes the second invocation. Attempts for the same logical ID represent one call.

Construct the witness by extending the largest contiguous chosen prefix and taking first occurrences in (slot, offset) order. A choice above a hole waits. The proof must connect invocation to admission, each choice to a prior issue and each observed result to actual application. The abstract body can be defined before every node has received it. This witness applies to ordered reads only.

## Executable boundary

A step consumes a real input or resumes recorded work. Given a represented local state and positive finite work budget, it returns a represented state, a bounded effect list and an owned continuation for unfinished work. A simulation maps it to zero or more legal raw steps preserving exactly the exposed events. Prove the preconditions at actual callers.

- Validate frame size, identity, arithmetic, tags, bounds and eligibility before use. An incomplete frame cannot be interpreted as a complete request. Explain rejected inputs and connection resets in the trace.
- Record enqueue, handoff, partial write, complete frame, receive and client observation at their correct boundaries. Only an authorized earlier send can justify a delivery. A queued response is not an observed result.
- Each buffer, waiter, credit and job has a tracked owner or sharing rule. Ignore stale completion generations. Cancellation cannot reclaim a body, prior result or phase witness needed for recovery.
- Demand a finite legal execution explaining every externally visible effect at the moment it is exposed. No later scheduling assumption can retroactively authorize it.

See [VERIFICATION.md](VERIFICATION.md) for proof obligations and distinguishing histories and [TRUSTED_BASE.md](TRUSTED_BASE.md) for what may be assumed. Read barriers, clock leases, persistence and restart each need a separate contract before making stronger claims.
