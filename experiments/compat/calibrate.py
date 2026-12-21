"""PI-only echo calibration; default prints a local plan, never contacts hosts."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shlex
import sys
import time
import uuid

from plan import HERE, PINS, read, require, role_check, verify, write, client_ids, check_client_cores
from check import reconcile, posint

Q=shlex.quote
WATCHDOG=210
CLIENT_START_WAIT=90
NS=10**9
LIFETIME=("parsed_groups","parsed_ops","reply_groups","reply_ops","short_replies",
          "reply_bytes","invalid","partial_eof","connection_errors","active_at_stop","elapsed_ns","cpu_ns")


def settings(a):
    require(a.rate in (650000,1000000,1300000),"rate")
    require(a.driver_cores in (3,6,12) and a.responders in (1,4,8),"resource grid")
    require(0<=a.delay_us<=1000000 and 0<=a.slow_us and a.delay_us+a.slow_us<=1000000,"delay")
    return dict(rate=a.rate,driver_cores=a.driver_cores,responders_per_target=a.responders,
                delay_us=a.delay_us,extra_slow_target_3_us=a.slow_us,kind="calibration; not COMPAT",
                benchmark_client=PINS["upstream"])


def validate_collection(out, ledger):
    """Separate file coverage, responder validity, and measured client accounting."""
    case=ledger["case"]
    start=ledger.get("start_ns")
    uid=ledger["trial_id"]
    clients=client_ids(read(out/"topology.json")[0])
    count, extra=divmod(case["total_clients"],len(clients))
    expected_clients={n:count+(i<extra) for i,n in enumerate(clients)}
    expected=ledger["expected_roles"]
    paths={f"node-{r['node']}/{uid}/{r['role']}":r for r in expected}
    raw=out/"raw"
    found={str(p.relative_to(raw)) for p in raw.glob("*/*/*") if p.is_dir()}
    missing=[]
    issues=[]
    rows=[]
    responders=[]
    totals=Counter()
    targets=Counter()
    roles={(n,"client") for n in clients}|{(n,f"echo-{i}") for n in (1,2,3)
            for i in range(ledger["config"]["responders_per_target"])}
    if len(expected)!=len(roles) or {(r["node"],r["role"]) for r in expected}!=roles:
        issues.append("planned participant coverage")
    if found!=set(paths):
        issues.append("unexpected or missing participant directories")
    for path,r in paths.items():
        directory=raw/path
        needed=["node.log","exit","pid","launch"]
        if r["role"]=="client":
            needed+=["client.json","start.json"]
        for name in needed:
            if not (directory/name).is_file():
                missing.append(path+"/"+name)
        if any(not (directory/name).is_file() for name in needed):
            continue
        try:
            log=(directory/"node.log").read_text().splitlines()
            require(log.count("READY")==1 and not any(l.startswith("ERROR ") for l in log),"readiness or error")
            require((directory/"exit").read_text().strip()=="0","unexpected process exit")
            if r["role"]=="client":
                require(read(directory/"client.json")==r["config"],"client config")
                require(read(directory/"start.json")=={"start_ns":start},"client gate")
                records=[json.loads(l[7:]) for l in log if l.startswith("RESULT ")]
                require(len(records)==1 and records[0]["node"]==r["node"],"client RESULT identity/count")
                rows.append(records[0])
            else:
                records=[json.loads(l[5:]) for l in log if l.startswith("ECHO ")]
                require(len(records)==1 and isinstance(records[0],dict),"missing/duplicate ECHO")
                e=records[0]
                require(e.get("scope")=="lifetime" and all(posint(e.get(k)) for k in LIFETIME),"invalid lifetime counters")
                require(e["elapsed_ns"]>0 and e["invalid"]==0,"invalid responder or elapsed time")
                require(e.get("affinity")==[r["cpu"]] and e.get("delay_us")==r["delay_us"],"affinity/delay mismatch")
                require(e["reply_groups"]<=e["parsed_groups"] and e["reply_ops"]<=e["parsed_ops"]
                        and e["parsed_groups"]<=e["parsed_ops"]<=64*e["parsed_groups"]
                        and e["reply_groups"]<=e["reply_ops"]<=64*e["reply_groups"],"group accounting")
                require(e["short_replies"]<=e["reply_ops"] and e["reply_bytes"]==11*e["reply_ops"]-8*e["short_replies"],"reply bytes")
                responders.append(dict(node=r["node"],role=r["role"],**e))
                totals.update({k:e[k] for k in LIFETIME if k not in ("elapsed_ns","cpu_ns")})
                targets[r["node"]]+=e["reply_ops"]
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            issues.append(f"{path}: {exc}")
    # Use the planned schedule even when a client record is missing.
    schedule={r["node"]:r["measured_worker_ops"] for r in expected if r["role"]=="client"}
    report=reconcile(case,rows,expected_clients,uid,start+4*NS if posint(start) else None,schedule) if set(schedule)==set(clients) else dict(consistency="unestablished",summary=None)
    if len(responders)!=sum(r["role"]!="client" for r in expected):
        issues.append("responder coverage incomplete")
    if any(targets[n]==0 for n in (1,2,3)):
        issues.append("a target returned no lifetime replies")
    summary=report.get("summary")
    if report["consistency"]!="consistent":
        issues.append("client accounting")
    if summary:
        # The echo never refuses. All its complete enqueued reply frames cover
        # warmup+measurement+drain. Measured parsed bytes/ops are only lower
        # bounds on that lifetime population; equality is not expected.
        if summary["rejected"] or summary["completed"]+summary["late"]>totals["reply_ops"] or summary["received_wire_bytes"]>totals["reply_bytes"]:
            issues.append("measured client replies exceed compatible lifetime observations or refusal")
    max_ops=sum(sum(r["measured_worker_ops"])+sum(r["warm_worker_ops"]) for r in expected if r["role"]=="client")
    if totals["parsed_ops"]>max_ops:
        issues.append("lifetime parsed ops exceed warmup+measurement schedule")
    return dict(missing_files=missing,issues=issues,client_measurement=report,
                responder_lifetime=responders,responder_lifetime_totals=dict(totals),
                note="lifetime totals include warmup/drain; measured client replies are a lower bound, not equality; enqueue is not NIC traffic")


def run_pi(a, config, clock=time):
    """Only the PI invokes this path on hosts; tests stub every host operation."""
    verify(a.donor)
    sys.path.insert(0,str(a.donor/"experiments"))
    import run
    from cluster import Remote,Topology
    from metrics import host_offer_rate
    from driver_pool import split_config
    topo=Topology.from_doc(read(a.preflight/"topology.json")[0])
    client_nodes=role_check(topo)
    preflight=read(a.preflight/"inventory.json")
    counts={len(preflight[str(n)]["client_cpus"]) for n in client_nodes}
    require(len(counts)==1,"inconsistent client CPU allocation")
    allocation=check_client_cores(client_nodes,counts.pop())
    require(a.driver_cores<=allocation,"driver cores exceed preflight client allocation")
    remote=Remote(a.ssh_user,a.identity,local_node_id=4)
    nodes=topo.active()
    servers=tuple(topo.by_id(n) for n in topo.replicas)
    clients=tuple(topo.by_id(n) for n in topo.clients)
    suite=read(HERE/"golden/cap128-only.json")
    suite.update(offered_ops_s=[a.rate],client_cores=a.driver_cores,repetitions=1,profile=False)
    case=run.cases(suite,topo)[0]
    uid=uuid.uuid4().hex
    root="/tmp/rabia-cal-"+uid
    folder=root+"/runs/"+uid
    a.out.mkdir(parents=True,mode=0o700)
    ledger=dict(config=config,case=case,trial_id=uid,remote_dir=root,commands=[],expected_roles=[],errors=[],cleanup_errors=[],
                execution_complete=False,cleanup_success=None,collection_success=None,measurement_valid=False,stage_elapsed_s={})
    write(a.out/"manifest.json",ledger)
    launched=[]
    first_echo=first_client=None
    t0=clock.monotonic()
    last=t0
    def mark(name):
        nonlocal last
        now=clock.monotonic()
        ledger["stage_elapsed_s"][name]=now-last
        ledger["elapsed_s"]=now-t0
        last=now
        write(a.out/"manifest.json",ledger)

    def budget(*, before_gate=False):
        now=clock.monotonic()
        # Conservative from start of first launch, not first READY. Reserve
        # gate lead, complete workload+per-group drain and normal stop margin.
        reserve=5+case["warmup_seconds"]+case["drain_gap_seconds"]+case["duration_seconds"]+case["request_timeout"]+10 if before_gate else 0
        require(first_echo is None or now+reserve<first_echo+WATCHDOG,"responder watchdog budget exhausted")
        if before_gate:
            require(first_client is None or now+5<first_client+CLIENT_START_WAIT,"client start-wait budget exhausted")

    launch_times={}
    def launch(node,path,argv,role):
        nonlocal first_echo,first_client
        budget(before_gate=True)
        if role=="client" and first_client is None:
            first_client=clock.monotonic()
        if role!="client" and first_echo is None:
            first_echo=clock.monotonic()
        launched.append((node,path,role))
        launch_times[path,node.id]=clock.monotonic()
        ledger["commands"].append(dict(node=node.id,folder=path,argv=argv,watchdog=WATCHDOG,
                                      elapsed_at_launch_s=clock.monotonic()-t0))
        run.start_node(remote,node,path,argv,WATCHDOG)
        budget(before_gate=True)

    def snapshot(label):
        data=dict(run.parallel(nodes,lambda n:(n.id,remote.command(n,"date +%s%N; cat /proc/stat /proc/net/dev; cat /proc/interrupts"))))
        write(a.out/f"{label}.json",data)

    def check_echo(wait=False,before_gate=False):
        deadline=clock.monotonic()+20
        while True:
            budget(before_gate=before_gate)
            statuses=run.parallel([(n,p) for n,p,r in launched if r!="client"],
                                  lambda np:run.status(remote,*np))
            budget(before_gate=before_gate)
            require(not any(s in ("EXITED","ERROR","RESULT") for s in statuses),"echo exited or failed")
            require(not wait or clock.monotonic()<deadline,"echo readiness timeout")
            if all(s=="READY" for s in statuses):
                return
            require(wait,"echo no longer ready")
            clock.sleep(.2)

    phase="preflight"
    try:
        # Scientific preflight of port/routing/placement, not deployment audit.
        inventory=run.preflight(remote,[topo],dict(suite,client_cores=allocation),a.out)
        for node in nodes:
            old=preflight[str(node.id)]
            require(all(inventory[node.id].get(k)==old.get(k) for k in ("boot_id","server_cpus","client_cpus","data_interface")),"allocation/placement changed")
        write(a.out/"topology.json",[read(a.preflight/"topology.json")[0]])
        plan=run.client_plan(topo,case["total_clients"])
        targets=run.target_plan(topo,case["total_clients"])
        for n in servers:
            cpus=inventory[n.id]["server_cpus"][:a.responders]
            require(len(cpus)==a.responders,"responder CPU allocation")
            for k,cpu in enumerate(cpus):
                ledger["expected_roles"].append(dict(node=n.id,role=f"echo-{k}",cpu=cpu,delay_us=a.delay_us+(a.slow_us if n.id==3 else 0)))
        for n in clients:
            offset,count=plan[n.id]
            cfg=dict(case,node=n.id,trial_id=uid,offset=offset,clients=count,targets=targets[n.id],
                     host_offer_rate=host_offer_rate(case,offset,count),addresses=[[s.tcp_ip,topo.client_port] for s in servers],seed=case["seed"])
            workers=list(split_config(cfg,a.driver_cores))
            ledger["expected_roles"].append(dict(node=n.id,role="client",config=cfg,
                cpus=inventory[n.id]["client_cpus"][:a.driver_cores],
                measured_worker_ops=[w["host_offer_rate"]*case["duration_seconds"] for w in workers],
                warm_worker_ops=[w["host_offer_rate"]*case["warmup_seconds"] for w in workers]))
        mark("preflight")
        phase="stage"
        for node in nodes:
            remote.command(node,"mkdir "+Q(root)+" && mkdir -p "+Q(folder))
        # Stage files before launching any watchdog or client's pre-start wait.
        for r in ledger["expected_roles"]:
            node=topo.by_id(r["node"]); path=folder+"/"+r["role"]
            remote.command(node,"mkdir "+Q(path))
            if r["role"]=="client":
                for mod in ("client.py","driver_pool.py"):
                    run.put(remote,node,path+"/"+mod,(a.donor/"experiments"/mod).read_text())
                run.put(remote,node,path+"/client.json",json.dumps(r["config"]))
            else:
                run.put(remote,node,path+"/echo.py",(HERE/"echo.py").read_text())
        mark("stage")
        phase="echo_ready"
        for r in ledger["expected_roles"]:
            if r["role"]=="client":
                continue
            node=topo.by_id(r["node"]); path=folder+"/"+r["role"]
            launch(node,path,["taskset","-c",str(r["cpu"]),"python3",path+"/echo.py","--serve","--bind",node.tcp_ip,
                             "--port",str(topo.client_port),"--delay-us",str(r["delay_us"])],r["role"])
        check_echo(wait=True,before_gate=True)
        mark("echo_ready")
        phase="client_ready"
        for r in ledger["expected_roles"]:
            if r["role"]!="client":
                continue
            node=topo.by_id(r["node"]); path=folder+"/client"
            launch(node,path,["taskset","-c",",".join(map(str,r["cpus"])),"python3",path+"/client.py",path+"/client.json",path+"/start.json"],"client")
        run.wait_for(remote,clients,folder,"READY",25)
        budget(before_gate=True)
        mark("client_ready")
        phase="gate"
        check_echo(before_gate=True)
        snapshot("before")
        bounds=run.clock_check(remote,nodes,100)
        require(set(bounds)=={n.id for n in nodes} and all(len(b)==2 and -100_000_000<=b[0]<=b[1]<=100_000_000 for b in bounds.values()),"clock evidence")
        ledger["clock_offset_bounds_ns"]=bounds
        budget(before_gate=True)
        start=clock.time_ns()+5*NS
        ledger["start_ns"]=start
        gate_deadline=clock.monotonic()+5
        run.parallel(clients,lambda n:run.put(remote,n,folder+"/client/start.json",json.dumps({"start_ns":start})))
        require(clock.monotonic()<gate_deadline and clock.time_ns()<start,"late gate publication")
        budget()
        mark("gate")
        phase="client_results"
        run.wait_for(remote,clients,folder,"RESULT",10+2+2+10+10)
        ledger["execution_complete"]=True
        budget()
        mark("client_results")
        phase="observations"
        check_echo()
        snapshot("after")
        budget()
        mark("observations")
    except Exception as exc:
        ledger["errors"].append(str(exc))
        ledger["failed_phase"]=phase
        mark("failed_"+phase)
    finally:
        for node,path,role in reversed(launched):
            try:
                run.stop_node(remote,node,path)
                if clock.monotonic()>=launch_times[path,node.id]+WATCHDOG:
                    ledger["errors"].append(f"node {node.id}/{role}: shutdown exceeded watchdog budget")
            except Exception as exc:
                ledger["cleanup_errors"].append(str(exc))
        ledger["cleanup_success"]=not ledger["cleanup_errors"]
        mark("cleanup")
    if not ledger["cleanup_success"]:
        print("Cleanup uncertain; retain remote logs; no collection",root)
        return 1
    if not launched:
        print("No participants launched; no raw collection",root)
        return 1
    try:
        ledger["collection_errors"]=run.collect_sweep(remote,nodes,root,a.out)
        transfer_ok=set(ledger["collection_errors"])=={n.id for n in nodes} and not any(ledger["collection_errors"].values())
        report=validate_collection(a.out,ledger)
        ledger["collection_success"]=transfer_ok and len(ledger["expected_roles"])==len(clients)+3*a.responders and not report["missing_files"]
        ledger["measurement_valid"]=bool(ledger["execution_complete"] and ledger["cleanup_success"] and ledger["collection_success"]
                                         and not ledger["errors"] and not report["issues"] and (a.out/"before.json").is_file() and (a.out/"after.json").is_file())
        write(a.out/"accounting.json",report)
    except Exception as exc:
        ledger["collection_errors"] = {"local":str(exc)}
        ledger["collection_success"]=False
    mark("collection_validation")
    return int(not ledger["measurement_valid"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rate",type=int,required=True)
    p.add_argument("--driver-cores",type=int,default=6)
    p.add_argument("--responders",type=int,default=8)
    p.add_argument("--delay-us",type=int,default=0)
    p.add_argument("--slow-us",type=int,default=0)
    p.add_argument("--pi-execute",action="store_true")
    p.add_argument("--donor",type=Path)
    p.add_argument("--preflight",type=Path)
    p.add_argument("--ssh-user")
    p.add_argument("--identity")
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    cfg=settings(a)
    if not a.pi_execute:
        print(json.dumps(cfg,indent=2))
    else:
        require(all((a.donor,a.preflight,a.ssh_user,a.out)),"PI inputs missing")
        verify(a.donor,checkout=True)
        raise SystemExit(run_pi(a,cfg))
