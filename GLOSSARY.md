# SMR glossary

Use these terms in code reviews, specifications, agent handoffs and experiment reports. **Name the role first and give the implementation and revision separately.** For example, “Both servers used the Rabia-RS V15b.6 benchmark client.” The benchmark client can stay fixed while the server changes.

The [sources](#sources) motivate the terminology. Some terms have several uses in the literature. The [project conventions](#project-conventions) give exact meanings for this repository. The [service specification](SPECIFICATION.md) governs behavior, the [measurement contract](EXPERIMENTS.md#measurement-contract) defines the metrics and the [verification ledger](VERIFICATION.md) records what has been proved.

## Roles and comparisons

| Term | Meaning in a study |
|---|---|
| Client | A participant invoking operations and observing responses. State whether a client count measures logical clients, processes, connections or hosts. |
| Benchmark client | The program issuing calls and measuring replies. The [Rabia-RS V15b.6 benchmark client](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py) also generates the workload. |
| Workload generator | Chooses operations, arguments and arrival times. A workload is the set of rules or trace it follows. |
| Benchmark harness | Coordinates the experiment, configures participants and collects results. The [V15b.6 controller](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/run.py) is part of the harness. |
| System under test | The components being evaluated. In the extraction study this is the replicated service. Report client and controller resources separately. |
| Baseline, control and candidate | The baseline is the reference configuration or measurement. A control holds the factor of interest at its reference setting. The candidate is the variant under evaluation. Identify which component changes. |
| Upstream implementation | The source of reused code or proofs. Pin repository, path and revision. Upstream describes provenance. A later experiment may use a different baseline. |

## State machine replication

| Term | Meaning |
|---|---|
| State machine replication (SMR) | Replicas implement a service by applying the same ordered commands according to a deterministic specification. |
| Replica, proposer, acceptor, learner | A replica hosts replicated service state. In Paxos a proposer issues proposals, acceptors promise and accept, and learners obtain evidence of a choice. One process may perform several roles. |
| Shard, log, lane | A shard is an independently replicated partition. A log orders operations for a shard. Parallel lanes in this project feed the same logical log. |
| Operation, invocation, response | An operation is a call such as `Get(1)`. Invocation and response mark its start and end in the client history. A request message is a means of conveying a call. |
| Attempt, retry | An attempt submits work. A retry is another attempt for the same logical invocation when the service supports stable identity. A timeout can leave the effect unknown. |
| Log slot, consensus instance, ballot | A slot is one log position. A per-slot instance chooses its value. A Paxos ballot identifies a proposal round. One slot may see many ballots. |
| Quorum | A set of distinct participants sufficient for a particular protocol step. State the eligibility and intersection rules. A storage acknowledgment and a consensus vote serve different purposes. |
| Chosen, learned, applied | Chosen describes a value justified by protocol evidence. Learned means a particular replica has established that choice. Applied means that replica has advanced its state machine through the slot. A client may still be waiting. |
| No-op, hole | A no-op occupies a decided slot with no service operations. A hole is a gap in a replica's known log and may already have a choice elsewhere. |
| Linearizability | A history must admit a legal sequential explanation preserving real-time precedence. If one call returns before another starts, the first must come earlier. Pending calls may need to be included to explain observed effects. |
| Safety, liveness | Safety rules out forbidden histories. Liveness states what eventually happens under specified assumptions. Slot decision, prefix catch-up and completion of an individual call are separate progress claims. |

## Benchmarking

| Term | What to report |
|---|---|
| Open-loop workload | Arrival times are scheduled independently of completions. Record missed opportunities when resources limit actual sends. |
| Closed-loop workload | A completion releases capacity for the next request, possibly after a think time. State the concurrency and grouping. |
| Offered load, submission rate | Report the scheduled operations per second and the rate actually submitted as separate quantities. State exactly where submission is counted. |
| Throughput | A rate with a named event and unit, such as client-observed completions/s, decisions/s or applied slots/s. These counts need not agree. |
| Latency | Name the start, end and population. Report the measurement window and late, refused, unknown and missed counts alongside percentiles. |
| Correctness oracle | A specification or checker that judges the observed outcome. A linearizability checker considers the recorded history, including operation arguments, return values and ordering constraints. |

## Project conventions

**Profiles.** `COMPAT` preserves the chosen upstream behavior. A new submission is fresh and can execute again. `REF` is the target reference profile with stable logical request IDs and saved first results. These are project labels. State the profile and revision with every claim.

**Trial and paired block.** A trial is one execution of a configuration with its own identity and outcome. A paired block groups two trials under the same planned conditions and seed. E0 repeats the control, including staging and rebuilding, to measure variation across the full workflow. The [pairing rules](EXPERIMENTS.md#e0-pairing) define when two trials are comparable.

**Units of work.** A client group bundles separate calls for transport. A consensus batch groups work for ordering. Transport coalescing packs messages into fewer writes. Each lane schedules a subset of slots. Keep each quantity in its own unit. For example, 64 operations in a client group do not imply 64 operations per decided slot.

**Rabia.** A gap proposal, the internal state `Empty`, the vote `Unknown`, a decided `NoOp` and an unlearned slot denote different things. See the [transition rules](SPECIFICATION.md#rabia). A replica may need to recover the choice, the corresponding payload or both.

**Scalar benchmark observations.** The following names map to [V15b.6 client code](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py#L82-L116). Preserve the field names in raw data.

| Field or term | Interpretation |
|---|---|
| `scheduled`, `unsent`, `sent` | In open loop, scheduled opportunities split into unsent offsets and offsets handed to the local writer. The writer can accept bytes before any server sees them. |
| `completed` | Measured call offsets with a well-formed, non-refusal reply observed strictly before the deadline. The scalar client computes `reads + writes`. A returned absence can count. |
| `late`, `rejected`, `unknown` | A non-refusal reply at or after the deadline, an explicit refusal, or a sent offset whose outcome the client could not determine. Invalid frames are protocol errors. |
| Client-observed goodput | For this benchmark, in-window completions divided by measurement seconds, subject to the [profile's counting rules](EXPERIMENTS.md#measurement-contract). This metric counts replies without checking returned values against the KV specification. |
| Validated result | Name the check and its scope, such as well-formed frame, reconciled counters, legal sequential result, linearizable recorded history or proved refinement. Each supports a different claim. |

[Worked example and local replay](docs/examples/benchmark-client.md) shows why two different return values can produce identical benchmark statistics.

**Older records.** Read “donor client” as “upstream benchmark client” and identify the version. The legacy evidence label `Donor` corresponds to `Upstream` in the verification ledger. Use “baseline server” when referring to the experimental role. Keep archived labels and raw identifiers intact.

## Sources

- Schneider, [the state machine approach](https://www.cs.cornell.edu/fbs/publications/ibmFault.sm.pdf), and Lamport, [Paxos Made Simple](https://www.microsoft.com/en-us/research/publication/paxos-made-simple/), for replication, roles and choice.
- Pan et al., [Rabia](https://arxiv.org/abs/2109.12616), for the randomized SMR protocol. The project specification defines the variants here.
- Herlihy and Wing, [Linearizability](https://www.cs.cmu.edu/~wing/publications/HerlihyWing90.pdf), for histories, real-time precedence and sequential legality.
- Cooper et al., [Benchmarking Cloud Serving Systems with YCSB](https://www.cs.albany.edu/~jhh/courses/readings/cooper.socc10.benchmarking.pdf), for the benchmark client, workload generator and performance measurements.
- Schroeder, Wierman and Harchol-Balter, [Open Versus Closed](https://www.usenix.org/legacy/event/nsdi06/tech/full_papers/schroeder/schroeder_html/), for workload models.
