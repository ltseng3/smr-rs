"""I1.1 offline-only planner. No deployment or remote calls."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_text())
GOLD = HERE / "golden"
NS = 10**9


def require(test, message):
    if not test:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def interpreter():
    import platform
    return dict(version=sys.version, executable_sha256=sha(Path(sys.executable)),
                implementation=platform.python_implementation(), platform=platform.platform())


def verify(d):
    # Git archive snapshots can be used offline, but all audited blobs must match.
    if (d / ".git").exists():
        require(subprocess.check_output(["git", "-C", str(d), "rev-parse", "HEAD"], text=True).strip()
                == PINS["upstream"], "wrong upstream revision")
        require(not subprocess.check_output(["git", "-C", str(d), "status", "--porcelain",
                                              "--untracked-files=all"], text=True), "upstream not clean")
    expected = {row[0] for row in PINS["tree"]}
    for name, mode, blob, size in PINS["tree"]:
        p = d / name
        require(mode in ("100644", "100755") and not p.is_symlink(), "unexpected source file mode")
        b = p.read_bytes()
        actual = hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest()
        require(len(b) == size and actual == blob, f"blob mismatch: {name}")
    # Reject extra experiment imports that could shadow stdlib, including ignored files.
    actual = {str(p.relative_to(d)) for p in (d / "experiments").rglob("*") if p.is_file()}
    require(actual == {p for p in expected if p.startswith("experiments/")}, "extra/missing experiment files")
    for name, digest in PINS["sha256"].items():
        require(sha(d / name) == digest, f"sha256 mismatch: {name}")


def role_check(topo):
    require(tuple(topo.replicas) == (1, 2, 3) and tuple(topo.clients) == (6, 7, 8)
            and topo.controller_node_id == 4 and len(topo.nodes) == 7, "not B0 matched topology")


def split(case, targets):
    """Independent arithmetic; targets indexed by host, from validated rotation."""
    rows = []
    for h, node in enumerate((6, 7, 8)):
        rate = case["offered_ops_s"] * (h+1) // 3 - case["offered_ops_s"] * h // 3
        p = 0
        for w in range(6):
            n = 128 // 6 + (w < 128 % 6)
            t = targets[node][p:p+n]
            r = rate * (p+n) // 128 - rate * p // 128
            row = dict(node=node, worker=w, global_offset=128*h+p, sockets=n, ops_s=r,
                       **{f"sockets_r{i}": t.count(i) for i in range(3)})
            for phase, duration in (("warm", case["warmup_seconds"]), ("measured", case["duration_seconds"])):
                ops = r*duration
                full, tail = divmod(ops, 64)
                cycles, remainder = divmod(full, n)
                distribution = [64*(cycles*t.count(i)+t[:remainder].count(i)) for i in range(3)]
                if tail:
                    distribution[t[remainder]] += tail
                row.update({f"{phase}_ops":ops, f"{phase}_groups":full+bool(tail),
                            f"{phase}_tail_ops":tail,
                            **{f"{phase}_r{i}_ops":distribution[i] for i in range(3)}})
            rows.append(row)
            p += n
    return rows


def plan(d, out, block, topology=None):
    verify(d)
    require(0 <= block <= (2**63-2026)//1000003, "invalid block")
    sys.path.insert(0, str(d / "experiments"))
    import run
    from cluster import Topology
    from driver_pool import split_config
    from metrics import host_offer_rate
    topology = topology or d / "experiments/topologies/apt8_three_matched.json"
    topo = Topology.load(topology)
    role_check(topo)
    out.mkdir(parents=True)
    suite = read(d / "experiments/suites/batch128.json")
    suite["consensus_batches"] = [128]
    require(suite == read(GOLD / "cap128-only.json"), "cap-only difference")
    write(out/"cap128-only.json", suite)
    suite["seed"] = 2026 + 1000003*block
    write(out/"suite.json", suite)
    closed = dict(suite, offered_ops_s=[0], total_clients=[96,192,384,576,768])
    require(dict(closed, seed=2026) == read(GOLD/"closed-sweep.json"), "closed suite difference")
    write(out/"closed-sweep.json", closed)
    def dry(name, path, extra=()):
        args = [sys.executable, "-B", "experiments/run.py", "--dry-run", "--topology", str(topology),
                "--suite", str(path), "--repetitions", "1", "--clock-tolerance-ms", "100", *extra]
        p = subprocess.run(args, cwd=d, text=True, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        (out/f"{name}.log").write_text(p.stdout+p.stderr)
        require(p.returncode == 0, f"{name} dry-run failed")
        cases = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
        require(len(cases)==1 and cases[0]["repeat"]==0 and cases[0]["consensus_batch"]==128, "dry-run cardinality")
        write(out/f"{name}-command.json", dict(argv=args, exit=p.returncode))
        return cases[0]
    case = dry("open", out/"suite.json")
    require(dict(case, seed=2026)==read(GOLD/"case-r0.json"), "resolved case differs")
    env = run.server_env(case)
    require(env==dict(line.split("=",1) for line in (GOLD/"server.env").read_text().splitlines()), "server env differs")
    require(len(env)==26, "environment cardinality")
    offsets = run.client_plan(topo,384)
    targets = run.target_plan(topo,384)
    # Each host repeats a rotated 0,1,2 sequence because the scheduler visits all hosts per round.
    independent = {n:[(128*h+i)%3 for i in range(128)] for h,n in enumerate((6,7,8))}
    require(targets==independent and offsets=={6:(0,128),7:(128,128),8:(256,128)}, "target/offset difference")
    rows = split(case,targets)
    with (GOLD/"schedule.csv").open() as f:
        golden = [{k:int(v) for k,v in row.items()} for row in csv.DictReader(f)]
    require(rows==golden, "schedule differs")
    for n,(offset,count) in offsets.items():
        cfg=dict(clients=count,offset=offset,host_offer_rate=host_offer_rate(case,offset,count),targets=targets[n])
        for row, shard in zip([r for r in rows if r["node"]==n],split_config(cfg,6),strict=True):
            require((row["sockets"],row["global_offset"],row["ops_s"]) ==
                    (shard["clients"],shard["offset"],shard["host_offer_rate"]), "worker split mismatch")
            require(all(row[f"sockets_r{i}"]==shard["targets"].count(i) for i in range(3)), "worker targets mismatch")
    totals={k:sum(r[k] for r in rows) for k in rows[0] if k not in ("node","worker","global_offset","measured_tail_ops","warm_tail_ops")}
    expected=read(GOLD/"schedule-totals.json")
    require(all(totals[k]==v for k,v in expected.items() if k!="meaning"), "schedule totals differ")
    closed_cases=[]
    for n in closed["total_clients"]:
        c=dry(f"closed-{n}",out/"closed-sweep.json",("--total-clients",str(n)))
        require(c==dict(case,total_clients=n,inflight=n*64,max_inflight_per_replica=n//3*64,offered_ops_s=0), "closed case differs")
        closed_cases.append(c)
    write(out/"planned.json", dict(schema="i1.plan.v1", status="planned-only", base=PINS["base"], server=PINS["upstream"],
          benchmark_client=PINS["upstream"], controller=PINS["upstream"], launch_wrapper_sha256=PINS["sha256"]["experiments/run.py"],
          modules_sha256={k:v for k,v in PINS["sha256"].items() if k.startswith("experiments/")},
          lock_sha256=PINS["sha256"]["Cargo.lock"], local_interpreter=interpreter(), actual_host_interpreters=None,
          build_command="cargo +1.99.1 build --locked --release --bin rabia-server", actual_binaries=None,
          block=block, proposed_order=["A","A-prime"] if block%2==0 else ["A-prime","A"], case=case,
          proof=dict(profile="COMPAT",ledger_revision=PINS["base"],entry="VERIFICATION.md (foundation; donor context)",
                     end_to_end="open", applicable_donor_proof=None),
          server_env=env, roles=dict(controller=4, replicas=[1,2,3], clients=[6,7,8]),
          client_plan=offsets, client_targets=targets, driver_seed=suite["seed"], server_seed=suite["seed"],
          worker_schedule=rows, totals=totals, full_enqueue_bytes=16*totals["measured_ops"]+5*totals["measured_groups"],
          gates=dict(clock_bound_ms=100,phase_late_ms=100,epoch_lead_s=5,measurement_relative_s=[4,14],
                     warm_residual=None,clean_final_snapshot=None),
          limits=dict(majority=2,active=16,merge_slots=32,app_capacity=64,reply_capacity=64,
                      horizon_slots=1000000,per_lane=62500),closed_cases=closed_cases))
    print(f"PASS six pinned dry-runs, 26 environment settings, 18 worker schedules; block {block}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--block",type=int,default=0)
    p.add_argument("--topology",type=Path)
    a=p.parse_args()
    plan(a.donor.resolve(),a.out.resolve(),a.block,a.topology.resolve() if a.topology else None)
