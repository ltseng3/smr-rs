# Experimental method and result register

**Question.** Under a common one-shard service contract, how much of the observed cost comes from proposal policy, preparation, dissemination, batching, scheduling and the strength of the guarantees? Start measurement before the first source extraction. A change may be worthwhile even when it makes a stronger guarantee more expensive.

## Results register

**No smr-rs measurements have been recorded.** The researcher supplied the following aggregate observations for CloudLab APT c6220 machines. These figures motivate experiments. The underlying per-trial data, binary hashes, exact manifests and measurement windows have not been established here.

| Reported system | Mean ops/s | Mean trial p50 ms | Mean trial p95 ms | Mean trial p99 ms |
|---|---:|---:|---:|---:|
| Rabia-RS V14 | 2,264,054.30 | 6.68 | 8.81 | 11.58 |
| Rabia-RS V15b.6 | 2,188,140.57 | 4.75 | 14.76 | 68.26 |

The V15b.6 median is lower while the mean trial p99 is about 5.9 times the V14 value. The summaries cannot identify the cause or establish statistical significance. Another observation on the same cluster was approximately **8–9 million ops/s for one Dragonboat shard** using a different client. Keep that observation outside matched comparisons. It is neither a multi-shard measurement nor an acceptance threshold.

Append new results with experiment ID, date, source and analysis revisions, profile, control, raw artifact reference and digest, sample count, failures, effect estimate, uncertainty, verification scope and limitations. Preserve old records. Corrections should point to the superseded record.

## Phase 0 and first extraction

Agent Infra starts with the [Rabia-RS V15b.6 run guide](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/docs/cloudlab.md#L65-L75), [controller](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/run.py), [benchmark client](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py), [metrics](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/metrics.py) and [example suite](https://github.com/ltseng3/rabia-rs/blob/199ac463020c12c445bfa92da183d78e7765fa3b/experiments/suites/batch128.json). Use the example to understand the schema. The historical rows have no confirmed suite here. Omit private addresses and credentials from publishable artifacts.

1. **Recover the control.** Obtain the original suite, topology, build options and raw run if available. Otherwise pick and name a fresh reproducible configuration. Record unknowns honestly. Pin each server and benchmark client revision. Hash binaries or, for interpreted clients, the scripts and interpreter.
2. **Validate the harness.** Reconcile count and histogram totals, one failure case and a successful local or archived trial. Check scheduled starts, warmup isolation, drain accounting and whether the client itself saturates. Keep the upstream latency convention in an explicit compatibility series.
3. **Estimate noise.** Repeat a control against itself in interleaved blocks on the same allocation. Inspect drift, tail variance, CPU placement and client headroom before setting a regression threshold. Retain observations even if a block fails.
4. **Measure extraction.** Compare the unmodified baseline server, initial import and each structural change with the same benchmark client, runtime and workload. Match compiler, CPU policy, queues, configuration and instrumentation. Label any unavoidable difference. Keep a separate comparison for changes to retry semantics or message layout.
5. **Keep the path small.** From Phase 0 support existing tests, smoke runs, aggregate client metrics, CPU and network measurements, raw records and paired reports. New component microbenchmarks, a general simulator and broad fault injection are Phase 5 work.

Agent Rabia provides the exact commands, flags, run identity, readiness condition, endpoint mapping and counter schema. Agent Infra owns the runner, measurement contract, validated archive and report. Agree on these before changing either side of the experiment.

## Comparison map

| Study | Control and treatment | What it can show | Main confounder to check |
|---|---|---|---|
| E0 | Control versus itself | Repeatability and attainable precision | Host drift, noisy neighbors, client limits |
| E1 | Pinned Rabia-RS baseline versus extracted `COMPAT` | Structural overhead at matched behavior | Build flags, lane count or changed client |
| E2 | Full-command versus reference ordering at fixed readiness, semantics and limits | Repeated bytes avoided versus extra fetching | Changing readiness at the same time |
| E3 | Rabia versus distributed per-slot Paxos in `REF` | Difference between two complete coordination mechanisms | NoOps, preemption and proposer policy |
| E4 | Distributed versus fixed proposer, both per-slot Paxos | Cost of concentrating initiation under this routing policy | Forwarding and proposer contention |
| E5 | Fixed per-slot proposer versus fixed-leader Multi-Paxos | Benefit of amortizing prepare in steady state | Different batching, activation, routing or failure policy |
| E6 | One optimization off versus on within each eligible engine | Mechanism effect and selected interactions | Coupled changes to capacity, budgets or guarantees |
| E7 | Same load before, during and after lag or a crash | Fixed-prefix catch-up and backlog behavior | Repair starving foreground work or vice versa |

These are planned studies. E2 needs a full-command control with the same readiness gate. If that control is unavailable, describe the combined change instead of attributing its effect to references alone. For E4 hold the failure-free schedule fixed and document takeover behavior. E5 keeps the proposer and forwarding path identical and reports activation separately.

### Matched and native comparisons

The primary series fixes profile, run limits, shard count, application, request and reply sizes, readiness, failure assumptions, completion rule, client mix, offered load and aggregate CPU budget. Start with three replicas and a majority. Charge forwarding, dissemination, repair, transport and auxiliary workers. Never count aggregate work across replicas as additional useful client operations.

A separate native series may tune each engine using equal resource and tuning budgets. Predeclare the search space and selection objective. Use separate tuning and reporting runs. Mark unsupported combinations explicitly. A gap between the two series can identify costs imposed by the shared design.

## Measurement contract

Use the [glossary](GLOSSARY.md#benchmarking) to name the workload, measured event and population. **A counted completion is an observation.** For the V15b.6 scalar benchmark client, `completed` counts well-formed, non-refusal replies before the deadline. Its client-observed goodput can be identical for different returned values. Report semantic checks separately. The [executable example](docs/examples/benchmark-client.md) distinguishes a wrong value, a malformed frame and a late reply.

Declare the primary endpoint and workload before collecting the comparison. A useful pair is goodput at a predeclared tail and failure budget, and p99 at equal offered load. Report throughput versus latency curves across the common range. If the budget is unresolved, publish curves without claiming a winner at a chosen threshold.

- **Open loop.** Schedule arrivals independently of replies. Record scheduled, attempted and actually sent rates, pacing misses and queueing delay. Measure from scheduled arrival to observed completion. Report send-to-completion separately. Keep grouped operations' timestamp convention explicit. An overloaded driver cannot silently lower the intended rate.
- **Closed loop.** Hold outstanding concurrency fixed and measure submission to completion. Report connection count, outstanding depth, client CPU and think time. This answers a different question from a fixed offered rate.
- **Windows.** Start fresh processes and a fresh run identity. Complete readiness probes, warm up and drain. Release the measured interval using a documented start barrier and monotonic local clocks. Record skew and failures. Stop offering work at the end, drain with a fixed timeout and report late and unresolved calls.
- **Goodput.** With warmup work excluded, count distinct logical operations whose first successful response is observed within the measured interval, divided by its duration. Count each operation inside a group. For `COMPAT` count fresh submissions and disclose retry policy. Do not count protocol messages, attempts or replicated applications as additional completions.
- **Latency.** For the measured invocation cohort report percentiles for observed successes, identify the cutoff and report late completions, timeouts, refusals and unknown outcomes alongside them. Separate the Rabia-RS in-window latency convention from any cohort extension. Never assign a successful latency to a timeout. A tail metric over survivors alone can conceal overload.
- **Aggregation.** Merge client histogram counts within a trial using common bins and units. Report bin resolution, overflow and sample count. Compute p50, p95 and p99 per trial. Do not average client quantiles. Label a mean of trial quantiles as such. Keep a pooled quantile across trials distinct.
- **Resources.** Count server and client CPU time, allocated cores, memory high-water marks and per-direction network bytes. Use window-aligned deltas where possible. Report whether values include startup, warmup or drain. Disclose instrumentation overhead with a paired run.

### Statistical plan

Randomize or counterbalance control and treatment order in paired blocks on the same hosts. Match workload seeds inside each block, vary them across blocks and record all actual orders. Replicate across allocations when making hardware-general claims. Use pilot variation to choose and then freeze repetition count, effect of interest, stopping rule, tolerable loss and exclusions before the reporting series.

For positive paired measurements report each pair and the ratio treatment/control. A default summary is the geometric mean ratio with a 95% interval resampling independent paired blocks. Cluster by allocation when measurements share that dependency. If there are too few independent units, show the individual differences and state that precision is unresolved. Treat the independent block as the replication unit. Zero completions and failures remain visible outside ratio summaries. Distinguish exploratory sweeps from confirmatory comparisons.

## Run record

The following YAML illustrates the fields Agent Infra should implement. Required nulls must be filled or explicitly marked unavailable with a reason. Store raw data before deriving summary tables.

```yaml
schema: 1
study: E1
trial: null
block: null
order: null
allocation: null
arm: null
profile: COMPAT
source: {server_sha: null, client_sha: null, runner_sha: null, dirty_diff: null}
build: {toolchain: null, flags: null, features: null, lock_hash: null, binaries: null}
proof: {level: null, theorem_ids: [], evidence: null, trust_revision: null}
hosts: {inventory: null, role_map: null, cpu_sets: null, network: null}
protocol: {engine: null, replicas: null, quorum: null, proposer: null, run_id: null}
config: {resolved: null, lanes: null, window: null, readiness: null, batch_limits: null}
workload: {mode: null, rate: null, clients: null, mix: null, sizes: null, keys: null, seed: null}
timing: {warmup_s: null, duration_s: null, drain_s: null, skew_ms: null, latency_origin: null}
counts: {scheduled: null, sent: null, success_in_window: null, late: null, rejected: null, unknown: null}
artifacts: {histograms: null, logs: null, counters: null, commands: null, hashes: null}
outcome: {status: null, reason: null}
```

Record all defaults in the resolved configuration, including peer frame coalescing, transport group size, consensus cap, batch wait, idle policy, coin configuration, retry rules, worker layout, storage and read mode. Preserve raw per-client and per-replica counters with units. Validate run identity, expected process exits and accounting. Record invalid harness runs separately from genuine system overload. Do not discard a slow or failed system trial as an infrastructure error.

## Mechanism studies and reference notes

Report useful decisions, NoOps, effective batch sizes, phase or ballot counts, conflicting proposals, bytes per logical operation, outstanding slots, ready-to-learn and learn-to-apply delay, body fetches, queue drops, admission pressure and the worst replica's lag. Name the denominator and observation point for each counter. For lag studies record the starting prefix, new work, catch-up rate and whether the backlog shrinks while load continues.

For each mechanism give a reader the minimal activation steps, valid engines, control, expected benefit, counterexample workload, performance change, proof and trusted-base deltas, maintenance burden and raw references. If reporting Rust or proof line counts, state how shared and generated code are counted and include verification time on a pinned host. Line count alone does not estimate proof difficulty.
