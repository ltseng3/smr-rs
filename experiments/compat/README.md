# COMPAT pilot

**PI on CloudLab** — [Start on node0 with a single setup block](I1.3-PI-Runbook.md).
Use the runbook even if older setup directories are still present. The offline commands below are for reviewers.

The launcher extends accepted I1.3 `268271c89441c23e61ff0fc24321bd1d51b8f7e6` to one, two or three dedicated client hosts and adds an explicit five-node 12-client-core capacity diagnostic. It uses upstream Rabia-RS V15b.6 `b0b058dc8ae3227ba235836b41edb1a4f4905053`. [D11](https://github.com/ltseng3/smr-rs/blob/f97bd627b5729e83a633c7fc31fb6ded6f4a011f/EXPERIMENTS.md#operator-model) applies. Validation so far is offline only.

## Offline validation (no hosts)

Python 3.11+; supply the pinned local D checkout or reviewed snapshot. The planner uses the actual D controller **only with --dry-run**, checks B0 goldens and writes new output directories. The default calibration invocation prints parameters. Unittest exercises synthetic records, in-memory framing and mocked host/process/clock operations, not a workload.

```bash
C="$PWD/experiments/compat"
D=/absolute/path/to/D
OUT="$(mktemp -d)"
python3 -B "$C/plan.py" --donor "$D" --out "$OUT/block0"
I1_DONOR="$D" python3 -B -m unittest discover -s "$C/tests" -v
python3 -B "$C/calibrate.py" --rate 1300000
```

Expect six dry runs per block, 26 server settings, and six worker schedules per client host by default (6, 12 or 18). The five-node 12-core diagnostic has twelve worker schedules. The seven-node planner still checks the original B0 goldens exactly. Cap128 suite changes only cap in upstream batch128.json, then block seed `2026 + 1000003*b`; CLI explicitly overrides repetitions to one (r0). The separate closed-loop 96/192/384/576/768 plans are dry-run only.

## Measurement contract and remaining limits

Unchanged B0: 3 replicas, separate controller, 3 × 6 benchmark client workers, 384 sockets, 128 per replica, cap128/group64, 1.3M offered/s, 2/2/10 s. Planned 13M measured ops in 203,136 groups, 209,015,680 enqueued scalar bytes if fully sent. Client-observed goodput counts well-framed non-refusal replies strictly before local deadline, not KV validity. Preserve all losses, late/unknown and zero-completion outcomes; pool 10 µs bins. With no refusals receipt byte count is 3N+8m for N complete normal frames; with unknown number of refusal groups use conservative bounds. Enqueue/complete receipt counts are not NIC traffic.

For five and six nodes, keep the same aggregate rate, socket count, replica allocation, durations and server environment. Each client host has respectively 384 or 192 sockets and six driver cores; the aggregate driver CPU budget differs from B0. Compute worker group counts and wire-byte bounds from that layout's plan. At 1.3M offered/s the five-node plan has 203,130 measured groups and the six-node plan has 203,136. With two client hosts the donor assigns 64/0/128 and 64/128/0 sockets to replicas 1/2/3, respectively. Preserve this distinction in interpretation; compare only within the same planned layout.

The optional five-node `--client-cores 12` diagnostic keeps the same 384 sockets, 1.3M baseline offered rate, replica CPU allocation, server environment and workload durations. Its 12 workers have 32 sockets each, 203,136 measured groups total and 209,015,680 planned enqueue bytes if fully sent. Treat this as a separate client allocation with the same seed and aggregate load as the six-core control. Preflight requires 12 physical cores on the client host and the calibration/analysis require the corresponding placement and worker observations. Extra cores may span NUMA sockets. Do not pool configurations or infer CPU-only causal effects without placement and repeatability evidence.

The 100 ms controller-relative clock bounds differ from 100 ms phase lateness. Per-group 10 s timeout permits drain/warm residual; no global cutoff/clean final replica snapshot. Profile coverage reuses pinned D `summarize_case` / `collect_profile`; sampled counters retain `profile_unix_ns` when supplied, but relaxed/asynchronous reads are not simultaneous. Installed/merged/applied differences are not exact backlog, holes or completed operations; million-slot horizon and 62,500/lane remain uncertain even with low aggregate installed. Actual profile CPU placement matters. No new instrumentation on baseline. Verification ledger at the documentation revision: upstream evidence, end-to-end refinement open. E1 launcher work, correctness-testing client and closed-loop live sweep deferred.
