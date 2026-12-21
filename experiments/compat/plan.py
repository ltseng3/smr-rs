"""I1.2 offline-only planner. No deployment or remote calls."""
import argparse
import csv
import dataclasses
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


def git_revision(path, expected):
    """Local clean checkout guard against accidental revision/worktree mix-ups."""
    revision=subprocess.check_output(["git","-C",str(path),"rev-parse","HEAD"],text=True).strip()
    require(revision==expected,"wrong local checkout revision")
    require(not subprocess.check_output(["git","-C",str(path),"status","--porcelain","--untracked-files=all"],text=True),
            "local checkout not clean")
    return revision


def verify(d, *, checkout=False):
    # A cooperative operator uses the declared revision. Offline review may use
    # a supplied source snapshot; actual PI stages require a clean Git checkout.
    if checkout or (d/".git").exists():
        git_revision(d,PINS["upstream"])
    else:
        require((d/"experiments/run.py").is_file(),"missing upstream source snapshot")


def client_ids(doc):
    """One controller, three replicas, one to three dedicated client hosts."""
    clients = tuple(doc["clients"])
    require(clients in ((6,), (6, 7), (6, 7, 8))
            and tuple(doc["replicas"]) == (1, 2, 3)
            and doc["controller_node_id"] == 4, "unsupported pilot topology")
    roles = {1: "replica", 2: "replica", 3: "replica", 4: "controller",
             **{n: "client" for n in clients}}
    require(len(doc["nodes"]) == len(roles)
            and {n["id"]: n["role"] for n in doc["nodes"]} == roles, "pilot role membership")
    return clients


def role_check(topo):
    return client_ids(dataclasses.asdict(topo))


def check_client_cores(clients, cores):
    require(type(cores) is int and (cores == 6 or (cores == 12 and len(clients) == 1)),
            "Use six client cores, or twelve with the five-node pilot")
    return cores


def split(case, targets):
    """Independent arithmetic for the existing equal-host socket allocation."""
    rows = []
    cursor = 0
    total = case["total_clients"]
    for node, assigned in targets.items():
        count = len(assigned)
        rate = case["offered_ops_s"] * (cursor+count) // total - case["offered_ops_s"] * cursor // total
        p = 0
        for w in range(case["client_cores"]):
            n = count // case["client_cores"] + (w < count % case["client_cores"])
            t = assigned[p:p+n]
            r = rate * (p+n) // count - rate * p // count
            row = dict(node=node, worker=w, global_offset=cursor+p, sockets=n, ops_s=r,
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
        cursor += count
    require(cursor == total, "socket schedule coverage")
    return rows


def plan(d, out, block, topology=None, client_cores=6):
    verify(d)
    require(0 <= block <= (2**63-2026)//1000003, "invalid block")
    sys.path.insert(0, str(d / "experiments"))
    import run
    from cluster import Topology
    from driver_pool import split_config
    from metrics import host_offer_rate
    topology = topology or d / "experiments/topologies/apt8_three_matched.json"
    topo = Topology.load(topology)
    clients = role_check(topo)
    check_client_cores(clients, client_cores)
    requested_topology=json.loads(json.dumps(dataclasses.asdict(topo)))
    out.mkdir(parents=True)
    suite = read(d / "experiments/suites/batch128.json")
    suite["consensus_batches"] = [128]
    require(suite == read(GOLD / "cap128-only.json"), "cap-only difference")
    write(out/"cap128-only.json", suite)
    suite["client_cores"] = client_cores
    suite["seed"] = 2026 + 1000003*block
    write(out/"suite.json", suite)
    closed = dict(suite, offered_ops_s=[0], total_clients=[96,192,384,576,768])
    require(dict(closed, seed=2026, client_cores=6) == read(GOLD/"closed-sweep.json"), "closed suite difference")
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
    require(dict(case, seed=2026)==dict(read(GOLD/"case-r0.json"), client_hosts=len(clients), client_cores=client_cores), "resolved case differs")
    env = run.server_env(case)
    require(env==dict(line.split("=",1) for line in (GOLD/"server.env").read_text().splitlines()), "server env differs")
    require(len(env)==26, "environment cardinality")
    offsets = run.client_plan(topo,384)
    targets = run.target_plan(topo,384)
    count = 384 // len(clients)
    # Independent witnesses for the donor's deterministic least-loaded
    # rotation at 384 sockets. Two clients have an asymmetric target mix.
    rotations = {1: ((0,1,2),), 2: ((0,2,2),(1,1,0)), 3: ((0,1,2),(2,0,1),(1,2,0))}
    independent = {n:[rotations[len(clients)][h][i%3] for i in range(count)]
                   for h,n in enumerate(clients)}
    require(targets==independent and offsets=={n:(h*count,count) for h,n in enumerate(clients)}, "target/offset difference")
    require(all(sum(t.count(i) for t in targets.values())==128 for i in range(3)), "replica socket balance")
    rows = split(case,targets)
    if len(clients)==3:
        with (GOLD/"schedule.csv").open() as f:
            golden = [{k:int(v) for k,v in row.items()} for row in csv.DictReader(f)]
        require(rows==golden, "B0 schedule differs")
    for n,(offset,count) in offsets.items():
        cfg=dict(clients=count,offset=offset,host_offer_rate=host_offer_rate(case,offset,count),targets=targets[n])
        for row, shard in zip([r for r in rows if r["node"]==n],split_config(cfg,client_cores),strict=True):
            require((row["sockets"],row["global_offset"],row["ops_s"]) ==
                    (shard["clients"],shard["offset"],shard["host_offer_rate"]), "worker split mismatch")
            require(all(row[f"sockets_r{i}"]==shard["targets"].count(i) for i in range(3)), "worker targets mismatch")
    totals={k:sum(r[k] for r in rows) for k in rows[0] if k not in ("node","worker","global_offset","measured_tail_ops","warm_tail_ops")}
    require(totals["sockets"]==case["total_clients"] and totals["ops_s"]==case["offered_ops_s"]
            and totals["measured_ops"]==case["offered_ops_s"]*case["duration_seconds"]
            and totals["warm_ops"]==case["offered_ops_s"]*case["warmup_seconds"], "schedule totals differ")
    if len(clients)==3:
        expected=read(GOLD/"schedule-totals.json")
        require(all(totals[k]==v for k,v in expected.items() if k!="meaning"), "B0 schedule totals differ")
    closed_cases=[]
    for n in closed["total_clients"]:
        c=dry(f"closed-{n}",out/"closed-sweep.json",("--total-clients",str(n)))
        require(c==dict(case,total_clients=n,inflight=n*64,max_inflight_per_replica=n//3*64,offered_ops_s=0), "closed case differs")
        closed_cases.append(c)
    write(out/"planned.json", dict(schema="i1.plan.v2", status="planned-only", base=PINS["base"], implementation_base=PINS["i1_1"], server=PINS["upstream"],
          benchmark_client=PINS["upstream"], controller=PINS["upstream"], documentation=PINS["documentation"],
          build_command="cargo +1.99.1 build --locked --release --bin rabia-server",
          block=block, proposed_order=["A","A-prime"] if block%2==0 else ["A-prime","A"], case=case,
          proof=dict(profile="COMPAT",ledger_revision=PINS["documentation"],entry="VERIFICATION.md#upstream-evidence and #theorem-ledger (no fresh proof)",
                     end_to_end="open", applicable_donor_proof=None),
          requested_topology=requested_topology, server_env=env, roles=dict(controller=4, replicas=[1,2,3], clients=list(clients)),
          client_plan=offsets, client_targets=targets, driver_seed=suite["seed"], server_seed=suite["seed"],
          worker_schedule=rows, totals=totals, full_enqueue_bytes=16*totals["measured_ops"]+5*totals["measured_groups"],
          gates=dict(clock_bound_ms=100,phase_late_ms=100,epoch_lead_s=5,measurement_relative_s=[4,14],
                     warm_residual=None,clean_final_snapshot=None),
          limits=dict(majority=2,active=16,merge_slots=32,app_capacity=64,reply_capacity=64,
                      horizon_slots=1000000,per_lane=62500),closed_cases=closed_cases))
    print(f"PASS six pinned dry-runs, 26 environment settings, {len(rows)} worker schedules; {len(clients)} client hosts; block {block}")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--block",type=int,default=0)
    p.add_argument("--topology",type=Path)
    p.add_argument("--client-cores",type=int,choices=(6,12),default=6)
    a=p.parse_args()
    plan(a.donor.resolve(),a.out.resolve(),a.block,a.topology.resolve() if a.topology else None, a.client_cores)
