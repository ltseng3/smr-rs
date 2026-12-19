"""PI-ONLY calibration driver; default prints local plan, never accesses hosts."""
import argparse
import json
from pathlib import Path
import shlex
import sys
import time
import uuid

from plan import HERE, PINS, read, require, role_check, verify, write, sha
Q=shlex.quote


def settings(a):
    require(a.rate in (650000,1000000,1300000),"rate")
    require(a.driver_cores in (3,6) and a.responders in (1,4,8),"resource grid")
    require(0<=a.delay_us<=1000000 and 0<=a.slow_us and a.delay_us+a.slow_us<=1000000,"delay")
    return dict(rate=a.rate,driver_cores=a.driver_cores,responders_per_target=a.responders,
                delay_us=a.delay_us,extra_slow_target_3_us=a.slow_us,kind="calibration; not COMPAT",
                responder_sha256=sha(HERE/"echo.py"), benchmark_client=PINS["upstream"])


def run_pi(a, config):
    """Only entered with explicit PI flag. Uses D supervision, clocks, collection."""
    verify(a.donor)
    sys.path.insert(0,str(a.donor/"experiments"))
    import run
    from cluster import Remote,Topology
    from metrics import host_offer_rate
    topo=Topology.from_doc(read(a.preflight/"topology.json")[0])
    role_check(topo)
    inventory=read(a.preflight/"inventory.json")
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
    ledger=dict(config=config,case=case,trial_id=uid,remote_dir=root,commands=[],errors=[],cleanup_errors=[])
    write(a.out/"manifest.json",ledger)
    roles=[]
    watchdog=210
    def launch(node,path,argv):
        roles.append((node,path))
        ledger["commands"].append(dict(node=node.id,folder=path,argv=argv,watchdog=watchdog))
        run.start_node(remote,node,path,argv,watchdog)
    def snapshot(label):
        data=dict(run.parallel(nodes,lambda n:(n.id,remote.command(n,"date +%s%N; cat /proc/stat /proc/net/dev; cat /proc/interrupts"))))
        write(a.out/f"{label}.json",data)
    try:
        # Repeat actual preflight: checks ports, routes, roles and physical cores, no setup.
        latest=run.preflight(remote,[topo],dict(suite,client_cores=6),a.out)
        for node in nodes:
            require(latest[node.id].get("boot_id")==inventory[str(node.id)].get("boot_id"),"allocation changed")
        inventory=latest
        for node in nodes:
            remote.command(node,"mkdir "+Q(root)+" && mkdir -p "+Q(folder))
        for n in servers:
            for k,cpu in enumerate(inventory[n.id]["server_cpus"][:a.responders]):
                path=folder+f"/echo-{k}"
                remote.command(n,"mkdir "+Q(path))
                run.put(remote,n,path+"/echo.py",(HERE/"echo.py").read_text())
                argv=["taskset","-c",str(cpu),"python3",path+"/echo.py","--serve","--bind",n.tcp_ip,
                      "--port",str(topo.client_port),"--delay-us",str(a.delay_us+(a.slow_us if n.id==3 else 0))]
                launch(n,path,argv)
        def check_echo():
            for node,path in roles:
                if "/echo-" in path:
                    require(run.status(remote,node,path)=="READY","echo not ready/alive")
        deadline=time.monotonic()+20
        while True:
            try:
                check_echo()
                break
            except ValueError:
                if time.monotonic()>deadline:
                    raise
                time.sleep(.2)
        plan=run.client_plan(topo,384)
        targets=run.target_plan(topo,384)
        for n in clients:
            path=folder+"/client"
            remote.command(n,"mkdir "+Q(path))
            for mod in ("client.py","driver_pool.py"):
                run.put(remote,n,path+"/"+mod,(a.donor/"experiments"/mod).read_text())
            offset,count=plan[n.id]
            cfg=dict(case,node=n.id,trial_id=uid,offset=offset,clients=count,targets=targets[n.id],
                     host_offer_rate=host_offer_rate(case,offset,count),
                     addresses=[[s.tcp_ip,topo.client_port] for s in servers],seed=case["seed"])
            run.put(remote,n,path+"/client.json",json.dumps(cfg))
            launch(n,path,["taskset","-c",",".join(map(str,inventory[n.id]["client_cpus"][:a.driver_cores])),
                           "python3",path+"/client.py",path+"/client.json",path+"/start.json"])
        run.wait_for(remote,clients,folder,"READY",25)
        check_echo()
        snapshot("before")
        ledger["clock_offset_bounds_ns"]=run.clock_check(remote,nodes,100)
        start=time.time_ns()+5*10**9
        ledger["start_ns"]=start
        run.parallel(clients,lambda n:run.put(remote,n,folder+"/client/start.json",json.dumps({"start_ns":start})))
        run.wait_for(remote,clients,folder,"RESULT",10+2+2+10+10)
        check_echo()
        snapshot("after")
        ledger["complete"]=True
    except Exception as exc:
        ledger["errors"].append(str(exc))
    finally:
        for node,path in reversed(roles):
            try:
                run.stop_node(remote,node,path)
            except Exception as exc:
                ledger["cleanup_errors"].append(str(exc))
        write(a.out/"manifest.json",ledger)
    if ledger["cleanup_errors"]:
        print("Cleanup uncertain; retain remote logs; no collection",root)
        return 1
    ledger["collection_errors"]=run.collect_sweep(remote,nodes,root,a.out)
    write(a.out/"manifest.json",ledger)
    # Independent reconciliation uses actual calibration worker split, not B0 tails.
    from check import reconcile
    records=[]
    for n in clients:
        try:
            log=(a.out/"raw"/f"node-{n.id}"/uid/"client/node.log").read_text()
            records.extend(json.loads(line[7:]) for line in log.splitlines() if line.startswith("RESULT "))
        except (OSError,ValueError):
            pass
    schedule={}
    for n in clients:
        offset,count=run.client_plan(topo,384)[n.id]
        rate=host_offer_rate(case,offset,count)
        p=0
        ops=[]
        for w in range(a.driver_cores):
            s=count//a.driver_cores+(w<count%a.driver_cores)
            ops.append((rate*(p+s)//count-rate*p//count)*case["duration_seconds"])
            p+=s
        schedule[n.id]=ops
    report=reconcile(case,records,{n.id:128 for n in clients},uid,
                     ledger.get("start_ns",0)+4*10**9,schedule)
    write(a.out/"accounting.json",report)
    return int(not ledger.get("complete") or bool(ledger["errors"]) or any(ledger["collection_errors"].values())
               or report["consistency"]!="consistent")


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
        raise SystemExit(run_pi(a,cfg))
