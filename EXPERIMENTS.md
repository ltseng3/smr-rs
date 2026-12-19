# Experimental method and result register

**Question.** Under a common one-shard service contract, how much of the observed cost comes from proposal policy, preparation, dissemination, batching, scheduling and the strength of the guarantees? Establish the baseline before attributing performance changes to extraction. A change may be worthwhile even when it makes a stronger guarantee more expensive.

## Results register

**No smr-rs measurements have been recorded.** The researcher supplied the following aggregate observations for CloudLab APT c6220 machines. These figures motivate experiments. The original per-trial data, exact manifests and measurement windows are unavailable. Start with a fresh control.

| Reported system | Mean ops/s | Mean trial p50 ms | Mean trial p95 ms | Mean trial p99 ms |
|---|---:|---:|---:|---:|
| Rabia-RS V14 | 2,264,054.30 | 6.68 | 8.81 | 11.58 |
| Rabia-RS V15b.6 | 2,188,140.57 | 4.75 | 14.76 | 68.26 |

The V15b.6 median is lower while the mean trial p99 is about 5.9 times the V14 value. The summaries cannot identify the cause or establish statistical significance. Another observation on the same cluster was approximately **8–9 million ops/s for one Dragonboat shard** using a different client. Keep that observation outside matched comparisons. It is neither a multi-shard measurement nor an acceptance threshold.

Append new results with experiment ID, date, source and analysis revisions, profile, control, raw artifact reference, sample count, failures, effect estimate, uncertainty, verification scope and limitations. Preserve old records. Corrections should point to the superseded record.

## Operator model

Under [D11](DECISIONS.md#d11--reproducible-experiments-with-trusted-operators--accepted), the operator is responsible for running the declared software on the intended hosts. The PI performs all CloudLab execution. Contributors should be able to repeat the experiment from the [run record](#run-record) and interpret its limits.

- **Record the experiment.** Identify the server, benchmark client, runner and analysis revisions. Save the build command, toolchain, flags, resolved workload, hardware, role mapping, CPU allocation, timing and trial IDs. Keep raw results, logs and failures. Use stable host labels in shared reports and keep private mappings outside the repository.
- **Check the observations.** Reconcile participant records, timing, exits, accounting and profile coverage. Preserve contradictory or incomplete records and explain which claims they prevent. A failed system trial is still an observation.
- **Trust the deployment.** Skip remote file checks, interpreter and standard library fingerprinting, and extra probes for deployment integrity. Trials require neither cryptographic binding of artifacts nor byte-identical builds. Keep any hashes already produced by upstream tools as optional metadata. Missing or different file hashes alone never invalidate a trial.

Source revisions identify the code to reproduce. [Source import rules](AGENTS.md#working-agreement) and [proof evidence](VERIFICATION.md#evidence-procedure) retain their own provenance requirements.

## Phase 0 and first extraction

Agent Infra starts with the [Rabia-RS V15b.6 run guide](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/docs/cloudlab.md#L65-L75), [controller](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/run.py), [benchmark client](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/client.py), [metrics](https://github.com/ltseng3/rabia-rs/blob/b0b058dc8ae3227ba235836b41edb1a4f4905053/experiments/metrics.py) and [example suite](https://github.com/ltseng3/rabia-rs/blob/199ac463020c12c445bfa92da183d78e7765fa3b/experiments/suites/batch128.json). Use the example to understand the schema. The historical rows have no confirmed suite here. Omit private addresses and credentials from publishable artifacts.

1. **Set up the control.** Use the pinned V15b.6 scalar configuration agreed at B0. Record the exact commands and any deviations. Describe historical settings that cannot be recovered as unknown.
2. **Validate the harness.** Reconcile count and histogram totals, one failure case and a successful local or archived trial. Check scheduled starts, warmup isolation, drain accounting and whether the client itself saturates. Keep the upstream latency convention in an explicit compatibility series.
3. **Estimate noise.** Repeat a control against itself in interleaved blocks on the same allocation. Inspect drift, tail variance, CPU placement and client headroom before setting a regression threshold. Retain observations even if a block fails.
4. **Measure extraction.** Compare the unmodified baseline server, initial import and each structural change with the same benchmark client, runtime and workload. Match compiler, CPU policy, queues, configuration and instrumentation. Label any unavoidable difference. Keep a separate comparison for changes to retry semantics or message layout.
5. **Keep the path small.** From Phase 0 support existing tests, smoke runs, aggregate client metrics, CPU and network measurements, raw records and paired reports. New component microbenchmarks, a general simulator and broad fault injection are Phase 5 work.

Agent Rabia provides the exact commands, flags, run identity, readiness condition, endpoint mapping and counter schema. Agent Infra owns the runner, measurement contract, validated archive and report. Agree on these before changing either side of the experiment.

### Pilot checks

Keep setup optional and separate from preflight, smoke, calibration and baseline trials. Stop on failure or uncertain cleanup, retain the evidence and avoid overwriting a prior run. Validate these stages offline before handing the commands to the PI.

- For calibration, record execution, cleanup, collection and validity separately. Check each expected responder's summary, CPU assignment, delay and exit. Compare counts over compatible windows. Missing responder logs leave headroom unestablished even when the benchmark client reports success.
- For the profiled baseline, reconcile the raw archive with the pinned controller summary. Check thread coverage at both endpoints, in-window replica samples and server errors. Preserve `profile_unix_ns` when available. Independently reconcile scalar frame sizes, counts and histograms. A stale OK summary cannot override a server error or missing profile observations.

These checks establish what the benchmark measured. A dedicated KV correctness client is deferred. The safety goal remains [end-to-end refinement](VERIFICATION.md#theorem-ledger).

## Comparison map

| Study | Control and treatment | What it can show | Main confounder to check |
|---|---|---|---|
| E0 | Two fresh runs of the same control | Full-workflow repeatability and attainable precision | Rebuild variation, host drift, client limits |
| E1 | Pinned Rabia-RS baseline versus extracted `COMPAT` | Structural overhead at matched behavior | Build flags, lane count or changed client |
| E2 | Full-command versus reference ordering at fixed readiness, semantics and limits | Repeated bytes avoided versus extra fetching | Changing readiness at the same time |
| E3 | Rabia versus distributed per-slot Paxos in `REF` | Difference between two complete coordination mechanisms | NoOps, preemption and proposer policy |
| E4 | Distributed versus fixed proposer, both per-slot Paxos | Cost of concentrating initiation under this routing policy | Forwarding and proposer contention |
| E5 | Fixed per-slot proposer versus fixed-leader Multi-Paxos | Benefit of amortizing prepare in steady state | Different batching, activation, routing or failure policy |
| E6 | One optimization off versus on within each eligible engine | Mechanism effect and selected interactions | Coupled changes to capacity, budgets or guarantees |
| E7 | Same load before, during and after lag or a crash | Fixed-prefix catch-up and backlog behavior | Repair starving foreground work or vice versa |

These are planned studies. E2 needs a full-command control with the same readiness gate. If that control is unavailable, describe the combined change instead of attributing its effect to references alone. For E4 hold the failure-free schedule fixed and document takeover behavior. E5 keeps the proposer and forwarding path identical and reports activation separately.

### E0 pairing

Repeat the complete control workflow, including staging and rebuilding. Match the declared source revisions, build settings, workload, seed, instrumentation, host roles and CPU placement within a block. Use separate trial and run IDs. Check that the recorded order and start/end times describe two non-overlapping executions. Associate each trial's manifest, logs and results by their recorded IDs and paths.

A pair can qualify when the builds have different hashes. If both summaries point to the same trial, the seed differs, or timing evidence is insufficient to establish the order, retain both attempts and report the reason the comparison is unavailable. Keep failed and zero-completion trials visible under the [statistical plan](#statistical-plan).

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

This example maps the information needed for a comparison. Existing manifests and logs can supply the fields directly. Fill applicable entries or explain missing observations. Store raw data before deriving summary tables. Existing `lock_hash`, `binaries` and artifact `hashes` entries are optional.

```yaml
schema: 1
study: E0
trial: null
block: null
order: null
allocation: null
arm: null
profile: COMPAT
source: {server_sha: null, client_sha: null, runner_sha: null, analysis_sha: null, dirty_diff: null}
build: {command: null, toolchain: null, flags: null, features: null}
proof: {level: null, theorem_ids: [], evidence: null, trust_revision: null}
hosts: {inventory: null, role_map: null, cpu_sets: null, network: null}
protocol: {engine: null, replicas: null, quorum: null, proposer: null, run_id: null}
config: {resolved: null, lanes: null, window: null, readiness: null, batch_limits: null}
workload: {mode: null, rate: null, clients: null, mix: null, sizes: null, keys: null, seed: null}
timing: {begin_ns: null, end_ns: null, warmup_s: null, duration_s: null, drain_s: null, skew_ms: null, latency_origin: null}
counts: {scheduled: null, sent: null, success_in_window: null, late: null, rejected: null, unknown: null}
artifacts: {histograms: null, logs: null, counters: null, commands: null}
outcome: {status: null, reason: null}
```

Record all defaults in the resolved configuration, including peer frame coalescing, transport group size, consensus cap, batch wait, idle policy, coin configuration, retry rules, worker layout, storage and read mode. Preserve raw per-client and per-replica counters with units. Validate run identity, expected process exits and accounting. Record invalid harness runs separately from genuine system overload. Do not discard a slow or failed system trial as an infrastructure error.

## Mechanism studies and reference notes

Report useful decisions, NoOps, effective batch sizes, phase or ballot counts, conflicting proposals, bytes per logical operation, outstanding slots, ready-to-learn and learn-to-apply delay, body fetches, queue drops, admission pressure and the worst replica's lag. Name the denominator and observation point for each counter. For lag studies record the starting prefix, new work, catch-up rate and whether the backlog shrinks while load continues.

For each mechanism give a reader the minimal activation steps, valid engines, control, expected benefit, counterexample workload, performance change, proof and trusted-base deltas, maintenance burden and raw references. If reporting Rust or proof line counts, state how shared and generated code are counted and include verification time on a pinned host. Line count alone does not estimate proof difficulty.
