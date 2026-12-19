# I1.1 · Fresh fixed-load COMPAT pilot

**Research status:** offline planning and synthetic checks only. No actual pilot, controller preflight, host deployment, server build, live client workload, proof or performance claim has been completed by Infra. PI alone executes CloudLab. Candidate from foundation `4d507fa09a20191e7060f6bb65a09b3df46e84ee`, D `b0b058dc8ae3227ba235836b41edb1a4f4905053`. No donor code is changed or copied into this project. The review-provided golden configuration and synthetic records are kept for regression. This is not reproduction of historical V14, V15b.6 or Dragonboat results.

## Offline only

Requires Python >=3.11 (standard library). Supply a clean, exact D checkout or matching source snapshot. Keep `-B` to avoid changing it with bytecode. No network or host activity follows these commands.

```bash
C="$PWD/experiments/compat"
D=/absolute/path/to/pinned/rabia-rs
OUT="$(mktemp -d)"
python3 -B "$C/plan.py" --donor "$D" --out "$OUT/block0"
I1_DONOR="$D" python3 -B "$C/tests/test_i1.py"
python3 -B "$C/calibrate.py" --rate 1300000
```

Expect six dry runs (open plus five individual closed-loop points), 26 environment assignments, 18 worker schedule rows and 12 unittest cases including subcases. `pins.json` freezes the audited D Git blobs and selected SHA-256; plan verifies all listed files and rejects extra experiment files. A source archive has no Git commit object, so blob equality is the evidence; PI requires a Git checkout. Planner uses original controller dry-run; target and schedule arithmetic checked independently against golden files. `planned.json` is NOT a realized manifest. Block seed convention is proposed, r0 for each arm. Closed series has zero offered load, width 64, 96/192/384/576/768 connections; no live commands for this series and no open-loop analysis of closed records.

## PI only · copy-ready command package

**Do not run this section on the agent or on a laptop pointed at CloudLab.** Start on the authorized controller (role 4), with a seven-host allocation, SSH policy/key verified by PI and no other workload. Use Bash. Private paths are declared once below, not committed. The topology must be a private copy of the matched template, with actual SSH hosts, assigned experiment IPv4 or `auto` for IPoIB, user and roles verified; do not run against the upstream template's literal addresses.

### 0. Source and private inputs

```bash
umask 077
export PYTHONDONTWRITEBYTECODE=1
export LC_ALL=C
# Fill these five private inputs before executing; never publish their values.
D="$HOME/rabia-rs-i1"
S="$HOME/smr-rs-i1"
PRIVATE="$HOME/i1-private"
SSH_USER='<your-cloudlab-user>'
IDENTITY="$HOME/.ssh/<your-key>"
mkdir -p "$PRIVATE"
TOPO="$PRIVATE/topology.json"
# Clone using your authenticated GitHub access, or use clean existing clones:
git clone https://github.com/ltseng3/rabia-rs "$D"
git -C "$D" checkout --detach b0b058dc8ae3227ba235836b41edb1a4f4905053
git clone --branch infra/i1-pilot https://github.com/ltseng3/smr-rs "$S"
git -C "$S" rev-parse HEAD # compare to reviewed candidate in handoff; detach to it
C="$S/experiments/compat"
cp "$D/experiments/topologies/apt8_three_matched.json" "$TOPO"
# EDIT $TOPO privately NOW. Verify actual node IDs, addresses, user and controller.
# If SSH host keys have not been verified, do that under your allocation's policy first.
cd "$D"
test "$(git rev-parse HEAD)" = b0b058dc8ae3227ba235836b41edb1a4f4905053
test -z "$(git status --porcelain --untracked-files=all)"
python3 -B "$C/plan.py" --donor "$D" --topology "$TOPO" --out "$PRIVATE/block0"
I1_DONOR="$D" python3 -B "$C/tests/test_i1.py"
RUN=(python3 -B experiments/run.py --topology "$TOPO" --ssh-user "$SSH_USER" --identity "$IDENTITY" --repetitions 1 --clock-tolerance-ms 100)
SUITE="$PRIVATE/block0/suite.json"
```

If a clone already exists, omit clone; use exact pins. A fresh output is required on every invocation. Run from D (not S), with private outputs *outside* D. Verify the host clocks, routing, no concurrent processes and intended physical-core allocation before setup. Retain private invocation JSON/log and exit for every command. No raw file editing or reuse after failure.

### 1. Setup, actual preflight, functional smoke (separate studies)

```bash
# Setup is optional and mutates hosts (sudo packages and Rust 1.99.1).
python3 -B "$C/invoke.py" --pi-execute --arm setup --record "$PRIVATE/setup-invocation.json" -- "${RUN[@]}" --suite "$SUITE" --setup --out "$PRIVATE/setup" >"$PRIVATE/setup.log" 2>&1
# Read the exit and log; STOP on failure. Never run setup without PI approval.
python3 -B "$C/invoke.py" --pi-execute --arm preflight --record "$PRIVATE/preflight-invocation.json" -- "${RUN[@]}" --suite "$SUITE" --preflight-only --out "$PRIVATE/preflight" >"$PRIVATE/preflight.log" 2>&1
# Read the exit/log. Expect 7 distinct boot IDs; six workload hosts, intended routes, ports and core masks.
python3 -B "$C/invoke.py" --pi-execute --arm smoke --record "$PRIVATE/smoke-invocation.json" -- "${RUN[@]}" --suite "$SUITE" --smoke --out "$PRIVATE/smoke" >"$PRIVATE/smoke.log" 2>&1
# Expect one cap4/closed/3-second trial, readiness Get(0) absence on each new replica,
# client exits 0, profile completion and summary OK. This is not a B0 archive.
sha256sum "$PRIVATE/smoke.tar.gz" > "$PRIVATE/smoke.tar.gz.sha256"
```

Inspect exits before each successive command. `--preflight-only` is **not offline**: discovers IPs, runs remote commands, binds test ports and examines client clock bounds; no source deployment. `--setup` also installs prerequisites. Smoke changes the case, including pipeline and transport width, and tests functional readiness only. If smoke fails, stop, retain artifacts; do not relax the profile/clock or retry silently. The B0 checker intentionally rejects smoke.

### 2. Calibration (separate non-service echo)

Calibrate at matching socket mapping, same unchanged driver, same 2/2/10 schedule, scalar framing and physical cores. Calibration replies are synthetic 7/8 eleven-byte, 1/8 three-byte (full groups), not KV results; no protocol/service safety inference. Explicit `--pi-execute` stages only echo and original client modules under fresh private remote paths; runs actual preflight, starts watchdogs with unique path tokens, checks echo/client readiness, clocks on six hosts then sets epoch, stops participants before collection. No server binary or consensus. Local default merely prints parameters. `SO_REUSEPORT` permits separate pinned echo processes; socket hashing may skew CPU load. Python timer granularity makes requested µs delay not equal to realized delay. Record this as a controlled perturbation, not an exact network emulator.

```bash
CAL=(python3 -B "$C/calibrate.py" --pi-execute --donor "$D" --preflight "$PRIVATE/preflight" --ssh-user "$SSH_USER" --identity "$IDENTITY")
# Initial rate steps with 6 driver cores, 8 responder cores per target; no injected delay.
for RATE in 650000 1000000 1300000; do
  "${CAL[@]}" --rate "$RATE" --driver-cores 6 --responders 8 --out "$PRIVATE/cal-rate-$RATE" || break
done
# Inspect all outcomes before variants. Hold driver cores fixed, change only responder cores.
for R in 1 4; do
  "${CAL[@]}" --rate 1300000 --driver-cores 6 --responders "$R" --out "$PRIVATE/cal-responder-$R" || break
done
# Hold responders fixed, change only driver cores, which changes worker partitions/tails.
"${CAL[@]}" --rate 1300000 --driver-cores 3 --responders 8 --out "$PRIVATE/cal-driver-3"
# Uniform requested 500-us delay, followed by extra 2 ms on replica target 3 alone.
"${CAL[@]}" --rate 1300000 --responders 8 --driver-cores 6 --delay-us 500 --out "$PRIVATE/cal-delay"
"${CAL[@]}" --rate 1300000 --responders 8 --driver-cores 6 --delay-us 500 --slow-us 2000 --out "$PRIVATE/cal-slow"
```

These variants are exploratory, not matched COMPAT arms. Stop on any failure/uncertain cleanup; do not continue loops or subsequent variants blindly. Review `manifest.json`, `accounting.json`, all raw logs/exits and `before.json`/`after.json` (date, /proc/stat, /proc/net/dev, interrupts). These coarse deltas include gate lead, warmup, drain, SSH overhead and idle; not window-aligned NIC rates. Echo per-process ECHO summary is full process lifetime CPU; check affinity, uneven socket distribution, group/byte counts, invalid frames, exit status. Driver mean/max process CPU includes drain, not equal to stable CPU utilization. Review per-host completed/scheduled, lag, pool/pacing misses, late, unknown, drain and p99. Demand at 1.3M with six drivers must not be assumed attainable; compare resource sensitivity separately. A rate cap means this design cannot demonstrate margin *above* 1.3M; until independent headroom is demonstrated report a joint client/responder/network bound, not a measured server limit. If finer window observation is needed, request a measured observer variant, not a silent baseline change.

### 3. Baseline single trial, then E0 paired repeatability

Each full donor controller invocation stages a committed snapshot on active hosts, builds each server with `cargo +1.99.1 build --locked --release --bin rabia-server`, hashes independently, creates fresh UUID/cluster identity, runs readiness/profiling, collects after stop and archives a gzip tar. No remote cleanup deletion or reused paths. Existing remote dirs remain until PI handles them after validation. Client and runner/profiler identities are distinct from server; same source does not imply same binary. The baseline archive does not contain actual interpreter digests; use the PI-only after-run probe outside measured windows.

```bash
run_arm () {
  local plan_dir="$1" run_name="$2" arm="$3"
  local raw="$PRIVATE/$run_name" analysis="$PRIVATE/$run_name-analysis" receipt="$PRIVATE/$run_name-invocation.json"
  python3 -B "$C/invoke.py" --pi-execute --arm "$arm" --record "$receipt" -- "${RUN[@]}" --suite "$plan_dir/suite.json" --out "$raw" >"$PRIVATE/$run_name.log" 2>&1
  local rc=$?
  printf 'controller exit=%s\n' "$rc"
  # A failed run may still have a validly collected archive. Preserve it.
  if [[ ! -f "$raw.tar.gz" ]]; then
    echo "NO ARCHIVE. Retain raw controller directory, invocation and remote files. STOP." >&2
    return 1
  fi
  sha256sum "$raw.tar.gz" > "$raw.tar.gz.sha256"
  chmod a-w "$raw.tar.gz" "$raw.tar.gz.sha256"
  python3 -B "$C/check.py" --archive "$raw.tar.gz" --plan "$plan_dir/planned.json" --out "$analysis"
  local check_rc=$?
  cp "$receipt" "$analysis/invocation.json"
  python3 -B "$C/collect_metadata.py" --pi-execute --donor "$D" --identity "$IDENTITY" --run-dir "$raw" --out "$analysis/host"
  local host_rc=$?
  [[ "$rc" == 0 && "$check_rc" == 0 && "$host_rc" == 0 ]]
}
# Single initial baseline (not part of E0 paired sample)
run_arm "$PRIVATE/block0" baseline single
# Review all artifacts before E0. Proposed order block 0 A then A-prime, block 1 reversed.
run_arm "$PRIVATE/block0" e0-b0-A A && run_arm "$PRIVATE/block0" e0-b0-Aprime A-prime
python3 -B "$C/pair.py" "$PRIVATE/e0-b0-A-analysis" "$PRIVATE/e0-b0-Aprime-analysis" --out "$PRIVATE/e0-b0-pair.json"
python3 -B "$C/plan.py" --donor "$D" --topology "$TOPO" --block 1 --out "$PRIVATE/block1"
run_arm "$PRIVATE/block1" e0-b1-Aprime A-prime && run_arm "$PRIVATE/block1" e0-b1-A A
python3 -B "$C/pair.py" "$PRIVATE/e0-b1-Aprime-analysis" "$PRIVATE/e0-b1-A-analysis" --out "$PRIVATE/e0-b1-pair.json"
```

This illustrates two counterbalanced blocks; **not a specified statistical sample size or stopping rule**. PI chooses further blocks, practical effect, exclusion policy, loss and tail budgets after pilot; retain every attempted arm and actual order, including unpaired failures. If cleanup is uncertain or an archive was not finalized, stop; never rerun using that path or kill processes by executable name. Inspect the controller log, manifest, watchdog paths; PI verifies ownership and quiescence before recovering raw files manually as a separate incomplete artifact. Never fabricate a complete archive. `pair.py` compares per-host binaries, fingerprints, role topology, seeds/order and distinct trial/cluster IDs. Its passing gate is conditional on recorded observations; not an automatic inclusion criterion. CPU/NIC calibration and proof remain separate.

### 4. Evidence and safe export

Raw tarball and digest write-protected locally; verify digest after download and retain original archive separately, private. `check.py` does not extract or modify it. Uses sibling output and checks digest before/after. `private.json` includes private mappings, source, logs-derived samples and reconstructed commands (not observed process argv); invocation and runtime fingerprints stay private. Controller source, actual roles/masks, binaries and post-run interpreter/module digests cannot be substituted by planned values. Interpreter fingerprint is a post-run observation, not proof of identical runtime environment throughout trial; repeat before/after if uncertain. Actual output paths, stdout, error strings, boot IDs, hostnames, addresses, SSH identity, reservations and cluster configs never leave the PI's private record.

```bash
# On the controller, before transferring:
sha256sum -c "$PRIVATE/baseline.tar.gz.sha256"
# Use the controller's printed scp command for the private raw archive only to your private workstation.
# To share with Architect, inspect ONLY the allowlisted analysis, never the raw/private/host tree.
python3 -m json.tool "$PRIVATE/baseline-analysis/shareable.json" | less
# Inspect pair JSON as well; verify absence of private mapping and credentials before sending.
```

Share only reviewed `shareable.json`, pair JSON, sanitized failure categories, analysis revision and archive digest. For a failed archive parse, upstream verdict stays unknown; private error is retained. Raw role commands are reconstructed from exact controller source + archived config/CPU masks where possible; donor does not persist actual argv. Missing timing values remain null. Keep controller stdout/stderr, invocation, failure metadata and raw files for no-archive cases. Before sharing actual fingerprints, manually redact paths, environment values, boot IDs and hostnames; report per-host equality, not host identity. Raw tar validation is bounded to 256 MiB per text member; very large logs need separately reviewed streaming analysis. The parser is for authorized local archives, not a hardened untrusted archive service.

## Interpretation and review boundary

Client-observed goodput is measured scheduled-cohort non-refusal framed replies strictly before local deadline divided by ten seconds. No KV oracle/no correctness history. Pacing from due (5 ms allowance); recorded dispatch lag is sampled after enqueue, not an exact send-by check. One 10 s per-group timeout; drain can reach beyond the interval, no global cutoff. Clock bounds relative to controller (100 ms) differ from local phase-lateness check (100 ms). Actual local epochs, one-way skew, warm residual and clean final replica snapshot remain unavailable. The pooled 10 µs bins are upper-edge nearest rank, late and unknown excluded from percentile but retained in denominator accounting. Enqueued application frames are not wire-level TCP/IP/NIC bytes. Refusal is one 3-byte reply per whole group. Receipt bounds are conservative because refusing-group count is unobserved.

For replica stats, installed sums lane controller counts, merged is contiguous merge progress, applied is application metric; sampled asynchronously with relaxed reads. 110/103/101 yields observed 7/2/9, next logical merge slot 104; never exact holes or completed operations. Use raw line order, no wall timestamp if not emitted. Inspect installed plus lane skew (per-lane stats not fully present), idle decisions, 3 startup probes, replays, pending/reserved/admission/byte ceilings and backlog. Million-slot global horizon, 62,500 per lane; aggregate installed cannot certify no lane exhausted. Idle slots and replay can consume horizon without client work. Missing lane-specific maxima and end snapshot leave horizon uncertain even with low aggregate. Server sampler can overlap eight server CPUs if no spare; record mask, do not compare across different placement. Proof ledger: foundation VERIFICATION.md at base documents donor-level evidence; refinement through executable runtime, I/O, recovery, merge and client history is **open**. Obtain exact applicable R1 ledger entry from Agent Rabia/Architect before claiming proof coverage. No inferred safety from successful smoke, goodput or accounting.

E0 is full-workflow repeatability (build/staging noise remains). E1 later: compare original and split launchers with same D baseline; then D versus byte-preserving R1 under same split launcher, matching benchmark client, configuration, profile and proof scope. No split launcher in I1.1. Do not use historical or Dragonboat numbers as matched controls. No measurements or correctness oracle at this boundary.
