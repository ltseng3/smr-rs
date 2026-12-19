# I1.2 · Fresh fixed-load COMPAT pilot

**PI alone executes CloudLab.** These tools and tests have only been validated offline; there is no performance result, safety proof, or historical reproduction. Base I1.1 `005b1e10ef33193995a8aef8985a6021ac728a63`; upstream Rabia-RS V15b.6 (D) `b0b058dc8ae3227ba235836b41edb1a4f4905053`. Follow [D11 and the operator model](https://github.com/ltseng3/smr-rs/blob/f97bd627b5729e83a633c7fc31fb6ded6f4a011f/EXPERIMENTS.md#operator-model): trust the declared deployment; preserve measurements, source/build settings and failed attempts. No remote fingerprinting or binary equality gate.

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

Expect six dry runs per block, 26 server settings, 18 worker schedules. Cap128 suite changes only cap in upstream batch128.json, then block seed `2026 + 1000003*b`; CLI explicitly overrides repetitions to one (r0). The separate closed-loop 96/192/384/576/768 plans are dry-run only.

## PI-only stages — one command at a time

**Before any live action:** review the candidate; reserve one seven-host allocation, verify SSH identity/host keys and private role mapping; keep other workloads off these hosts. No concurrent sessions on the same allocation. Each `pi_stage.py` invocation runs exactly one stage; it creates a fresh attempt directory, controller log and invocation receipt. Its persistent `BLOCKED` directory is created **before** the controller starts, removed only on successful publication/validation. Any failure, interruption, missing archive, lost receipt or uncertain cleanup blocks later stages even if extra commands are pasted. The marker is local to the session, not a distributed lock. No automatic retry, remote deletion or broad kill command.

### 0. Prepare local checkouts and private inputs

In Bash on the authorized controller role 4. Use existing clean checkouts or clone the named repositories yourself; do not overwrite an edited topology. Supply a new session and a private, explicitly edited mapping (the upstream example is a template only). All private paths outside checkouts.

```bash
umask 077
export PYTHONDONTWRITEBYTECODE=1
export LC_ALL=C
D="$HOME/rabia-rs-i1"
S="$HOME/smr-rs-i1"
PRIVATE="$HOME/i1-private-NEW-SESSION"
TOPO="$HOME/cloudlab-topology-reviewed.json"
SSH_USER='<your-cloudlab-user>'
IDENTITY="$HOME/.ssh/<your-key>"
INFRA_REV='<reviewed-I1.2-full-commit>'
# Obtain clean clones if not already present:
# git clone https://github.com/ltseng3/rabia-rs "$D"
# git clone --branch infra/i1-pilot https://github.com/ltseng3/smr-rs "$S"
git -C "$D" checkout --detach b0b058dc8ae3227ba235836b41edb1a4f4905053
git -C "$S" checkout --detach "$INFRA_REV"
C="$S/experiments/compat"
test -f "$TOPO" # edit privately first; no command copies over this input
test -z "$(git -C "$D" status --porcelain)"
test -z "$(git -C "$S" status --porcelain)"
mkdir "$PRIVATE" # fresh session, must not exist yet
python3 -B "$C/plan.py" --donor "$D" --topology "$TOPO" --out "$PRIVATE/block0"
PI=(python3 -B "$C/pi_stage.py" --pi-execute --donor "$D" --work "$PRIVATE" --topology "$TOPO" --infra-revision "$INFRA_REV" --ssh-user "$SSH_USER" --identity "$IDENTITY")
B0=(--plan-dir "$PRIVATE/block0")
```

Stop if any preparation command fails. Plans snapshot the private requested mapping; do not share full plans without redaction. Python stages recheck clean pinned local clones and the saved plan/mapping before any host action. A controller invocation uses the declared Rust 1.99.1 toolchain: `cargo +1.99.1 build --locked --release --bin rabia-server` per replica. D stages/rebuilds each live service trial, archives the outputs, and may record binary hashes as informational metadata.

### 1. Optional setup — skip if prerequisites already installed

**Mutates hosts** (sudo packages/Rust); only run after explicit PI approval.

```bash
"${PI[@]}" setup "${B0[@]}" --allow-setup
```

### 2. Preflight

```bash
"${PI[@]}" preflight "${B0[@]}"
```

Inspect `preflight/run/{inventory,topology,clock-preflight}.json` and log. Must have seven distinct machines, correct routes, physical-core masks, free ports and clocks. Preflight contacts machines but does not deploy or build.

### 3. Functional smoke

```bash
"${PI[@]}" smoke "${B0[@]}"
```

Inspect `smoke/run.tar.gz` and log. D smoke is its own cap4/closed/3-second trial, not B0. Verify completed readiness, exits, profiling and OK summary. No performance claim.

### 4. Calibration — separate from KV and consensus

Execute each command separately, inspect its outcome before the next. Initial steps keep six driver cores and eight echo processes per target. The fixed exploratory resource/delay variants from I1.1 are unchanged.

```bash
"${PI[@]}" calibrate "${B0[@]}" --rate 650000
```

```bash
"${PI[@]}" calibrate "${B0[@]}" --rate 1000000
```

```bash
"${PI[@]}" calibrate "${B0[@]}" --rate 1300000
```

Vary responder resources independently of drivers; then driver resources independently of responders. Uniform delay followed by the same delay plus a slow target. The following are separate invocations, not a loop (on any failure the session blocks).

```bash
"${PI[@]}" calibrate "${B0[@]}" --responders 1
"${PI[@]}" calibrate "${B0[@]}" --responders 4
"${PI[@]}" calibrate "${B0[@]}" --driver-cores 3
"${PI[@]}" calibrate "${B0[@]}" --delay-us 500
"${PI[@]}" calibrate "${B0[@]}" --delay-us 500 --slow-us 2000
```

Each attempt has `run/manifest.json`, `run/accounting.json`, raw logs/exits, topology/inventory and before/after host counter snapshots. Four separate flags: execution_complete, cleanup_success, collection_success, measurement_valid. Only the last (with successful execution/cleanup/collection) permits the stage to pass. Missing responder files, bad exit, invalid framing, wrong affinity/delay and contradictory counts prevent a valid calibration. Per-target lifetime coverage is required, not equal activity on each SO_REUSEPORT worker. Partial EOF and connection losses are observations, not automatically invalid; malformed request framing is invalid.

Echo counts **lifetime** parsed groups/ops, enqueued reply groups/ops/bytes, 3-byte replies, partial EOF, CPU and elapsed time. Client counts concern the **10-second measured cohort**; compare lower bounds, not equality, to the lifetime totals. Replies are synthetic 7/8 eleven-byte and 1/8 three-byte for full groups, independent of semantics. CPU/NIC brackets include startup/gate, warmup/drain/idle, not exactly the measured window. Review lag, pacing/pool misses, per-worker CPU, late/unknown, drain, per-target response counts and network counters. Requested delay is not exact realized delay. The source ceiling is 1.3M offered/s; do not infer capacity/headroom above it. Report joint driver/responder/network bound until headroom is demonstrated. The three initial rate trials must succeed before baseline; PI reviews calibration evidence before proceeding.

### 5. Initial baseline

```bash
"${PI[@]}" baseline "${B0[@]}"
```

Inspect `baseline/run.tar.gz`, `baseline/analysis/{private,shareable}.json`, controller/analysis logs and invocation. The checker replays D's actual summarizer on temporary raw copies, including endpoint thread/queue profile checks and server errors. Independent accounting, configuration, raw exits, observed upstream status, replay status and profile completeness are separate. A stale OK summary cannot establish validity. Raw archive remains unchanged; no checksum or deployment audit needed.

### 6. E0 paired repeatability

After reviewing the baseline archive, separate trials on the same allocation: block 0 A then A-prime; block 1 reverse. Same seed per block, fresh run/trial/cluster identities; full workflow includes rebuild. No automatic multi-trial loop.

```bash
"${PI[@]}" e0 "${B0[@]}" --arm A
```

```bash
"${PI[@]}" e0 "${B0[@]}" --arm A-prime
```

```bash
python3 -B "$C/pair.py" "$PRIVATE/e0-b0-A" "$PRIVATE/e0-b0-A-prime" --out "$PRIVATE/e0-b0-pair.json"
```

```bash
python3 -B "$C/plan.py" --donor "$D" --topology "$TOPO" --block 1 --out "$PRIVATE/block1"
B1=(--plan-dir "$PRIVATE/block1")
"${PI[@]}" e0 "${B1[@]}" --arm A-prime
```

```bash
"${PI[@]}" e0 "${B1[@]}" --arm A
```

```bash
python3 -B "$C/pair.py" "$PRIVATE/e0-b1-A-prime" "$PRIVATE/e0-b1-A" --out "$PRIVATE/e0-b1-pair.json"
```

Inspect each pair result before proceeding. Pair gate uses ordinary records: same planned source/config/seed, actual role mapping, stable CPU allocation, distinct trial/cluster/paths, successful collected measurement and ordered non-overlapping controller times. Original recorded paths are compared even after copying a private session to another machine. No binary equality, remote audit, fingerprints or cryptographic binding. The two blocks are illustrations, not a sample-size/stopping rule. PI chooses reporting policy and practical effects after observing pilot variation; keep failed/zero/unpaired attempts.

### Failure and export

If a stage returns nonzero or `BLOCKED` remains: **STOP**. Keep the whole private session, log, invocation, run tree and any finalized archive. If the controller failed with an archive, the stage still runs local analysis for diagnosis. If no archive exists, do not manufacture a complete run from partial logs. PI alone establishes process quiescence (by the recorded unique trial paths/watchdogs) before manually salvaging remaining files or starting a **new session** with fresh outputs. Do not remove BLOCKED to continue a failed sequence or run another session while cleanup is uncertain. Separate analysis is always available; use a fresh analysis output:

```bash
python3 -B "$C/check.py" --donor "$D" --infra-revision "$INFRA_REV" --archive "$PRIVATE/baseline/run.tar.gz" --plan "$PRIVATE/baseline/plan.json" --out "$PRIVATE/baseline-reanalysis"
```

This command is offline and does not alter the raw archive. Preserve private maps/paths, boot IDs, SSH settings, logs (including arbitrary errors), run/plan/receipt and topology. Share reviewed `shareable.json`, pair summary and sanitized evidence using stable host labels, not the private tree. Actual artifacts and failure outcomes remain the PI's private record. The checker reads authorized local archives (bounded text members), not arbitrary untrusted tar services.

## Measurement contract and remaining limits

Unchanged B0: 3 replicas, separate controller, 3 × 6 benchmark client workers, 384 sockets, 128 per replica, cap128/group64, 1.3M offered/s, 2/2/10 s. Planned 13M measured ops in 203,136 groups, 209,015,680 enqueued scalar bytes if fully sent. Client-observed goodput counts well-framed non-refusal replies strictly before local deadline, not KV validity. Preserve all losses, late/unknown and zero-completion outcomes; pool 10 µs bins. With no refusals receipt byte count is 3N+8m for N complete normal frames; with unknown number of refusal groups use conservative bounds. Enqueue/complete receipt counts are not NIC traffic.

The 100 ms controller-relative clock bounds differ from 100 ms phase lateness. Per-group 10 s timeout permits drain/warm residual; no global cutoff/clean final replica snapshot. Profile coverage reuses pinned D `summarize_case` / `collect_profile`; sampled counters retain `profile_unix_ns` when supplied, but relaxed/asynchronous reads are not simultaneous. Installed/merged/applied differences are not exact backlog, holes or completed operations; million-slot horizon and 62,500/lane remain uncertain even with low aggregate installed. Actual profile CPU placement matters. No new instrumentation on baseline. Verification ledger at the documentation revision: upstream evidence, end-to-end refinement open. E1 launcher work, correctness-testing client and closed-loop live sweep deferred.
