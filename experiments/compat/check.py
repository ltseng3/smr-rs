"""Independent open-loop accounting; read raw archives without extracting or changing them."""
import argparse
from collections import Counter
import itertools
import json
import math
from pathlib import Path, PurePosixPath
import re
import tarfile
import copy
import tempfile
import sys

from plan import PINS, read, require, write, GOLD, verify, client_ids, check_client_cores

COUNTS = ("scheduled","sent","sent_groups","unsent","pacing_missed","pool_missed",
          "pre_send_failed","completed","reads","writes","late","rejected","unknown",
          "sent_wire_bytes","received_wire_bytes","errors","start_late_ns","drain_ns","max_dispatch_lag_ns")


def posint(x):
    return type(x) is int and x >= 0


def percentile(hist, percent):
    rank = (sum(hist.values())*percent+99)//100
    if not rank:
        return None
    for b,n in sorted(hist.items()):
        rank -= n
        if rank <= 0:
            return (b+1)*10000/1e6
    raise AssertionError("histogram rank")


def reconcile(case, records, expected, trial, start, schedule):
    """schedule maps host -> measured operations in each worker, all groups fixed width.
    Never apply this open-loop function to closed-loop rows."""
    require(case["offered_ops_s"]>0 and case["client_protocol"]=="scalar", "open scalar only")
    duration=case["duration_seconds"]
    issues=[]
    hist=Counter()
    hosts=[]
    seen=[]
    for row in records:
        if not isinstance(row,dict):
            issues.append("malformed record")
            continue
        n=row.get("node")
        if type(n) is not int or n not in expected:
            issues.append("unexpected host")
            continue
        seen.append(n)
        bad=[]
        def test(ok, code):
            if not ok:
                bad.append(code)
        test(row.get("trial_id")==trial, "trial_identity")
        test(type(row.get("clients")) is int and row["clients"]==expected[n], "clients")
        test(type(row.get("measurement_seconds")) is int and row["measurement_seconds"]==duration, "duration")
        test(posint(row.get("scheduled_measurement_ns")) and row["scheduled_measurement_ns"]==start,"scheduled_measurement_ns")
        test(type(row.get("bin_ns")) is int and row["bin_ns"]==10000,"bin_ns")
        fields_ok=all(posint(row.get(k)) for k in COUNTS)
        test(fields_ok,"missing_or_invalid_counters")
        for k in ("process_cpu_seconds","max_worker_cpu_seconds"):
            v=row.get(k)
            test(type(v) in (int,float) and math.isfinite(v) and v>=0,k)
        workers=row.get("worker_cpu_seconds")
        if workers is not None or case.get("client_cores")==12:
            ok=(isinstance(workers,list) and len(workers)==len(schedule[n])
                and all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in workers))
            test(ok,"worker_cpu_coverage")
            if ok and all(type(row.get(k)) in (int,float) for k in ("process_cpu_seconds","max_worker_cpu_seconds")):
                test(math.isclose(sum(workers),row["process_cpu_seconds"],rel_tol=1e-9,abs_tol=1e-9)
                     and math.isclose(max(workers),row["max_worker_cpu_seconds"],rel_tol=1e-9,abs_tol=1e-9),"worker_cpu_accounting")
        h=Counter()
        raw_hist=row.get("histogram")
        hist_ok=isinstance(raw_hist,dict)
        if hist_ok:
            for k,v in raw_hist.items():
                if not isinstance(k,str) or not re.fullmatch(r"0|[1-9][0-9]*",k) or not posint(v) or v==0:
                    hist_ok=False
                    break
                b=int(k)
                if b >= duration*100000: # latency starts at due in measured cohort; strictly before end.
                    hist_ok=False
                    break
                h[b]=v
        test(hist_ok,"histogram_bins")
        if fields_ok:
            r=row
            test(r["scheduled"]==sum(schedule[n]),"scheduled")
            test(r["scheduled"]==r["sent"]+r["unsent"],"scheduled_identity")
            test(r["unsent"]==r["pacing_missed"]+r["pool_missed"]+r["pre_send_failed"],"unsent_identity")
            test(r["sent"]==r["completed"]+r["late"]+r["rejected"]+r["unknown"],"sent_identity")
            test(r["completed"]==r["reads"]+r["writes"],"completed_identity")
            test(hist_ok and r["completed"]==sum(h.values()),"histogram_mass")
            test(r["errors"]==0,"client_errors")
            test(r["start_late_ns"]<=100_000_000,"phase_lateness")
            width=case["transport_batch"]
            full=sum(v//width for v in schedule[n])
            tails=[v%width for v in schedule[n] if v%width]
            if width>1 and 1 not in tails:
                possible=any(0<=r["sent_groups"]-len(subset)<=full and
                     width*(r["sent_groups"]-len(subset))+sum(subset)==r["sent"]
                     for size in range(len(tails)+1) for subset in itertools.combinations(tails,size))
                test(possible,"sent_group_schedule")
                test(r["sent_wire_bytes"]==16*r["sent"]+5*r["sent_groups"],"sent_wire_bytes")
            else:
                test(r["sent_groups"]<=r["sent"]<=width*r["sent_groups"],"sent_groups")
                # Singleton counts not observable: no exact framing claim.
                test(16*r["sent"]<=r["sent_wire_bytes"]<=16*r["sent"]+5*r["sent_groups"],"sent_wire_bounds")
            normal=r["completed"]+r["late"]
            # Each whole-group refusal is exactly one short frame. Number of refusing groups
            # is unobserved; use conservative bounds, not exact reconstructed receipt.
            lo=(r["rejected"]+width-1)//width
            hi=min(r["rejected"],r["sent_groups"])
            receipt=r["received_wire_bytes"]
            test(3*(normal+lo)<=receipt<=11*normal+3*hi,"received_wire_bounds")
            if r["rejected"]==0:
                test((receipt-3*normal)%8==0,"received_wire_congruence")
            # With refusals the group count is not observed. Do not pretend
            # there is a unique normal-frame size mix.
        issues.extend(f"host {n}: {b}" for b in bad)
        if not bad:
            hist.update(h)
        hosts.append(dict(node=n,issues=bad,counts={k:row.get(k) if posint(row.get(k)) else None for k in COUNTS},
                          process_cpu_seconds=row.get("process_cpu_seconds") if type(row.get("process_cpu_seconds")) in (int,float) and math.isfinite(row["process_cpu_seconds"]) else None,
                          max_worker_cpu_seconds=row.get("max_worker_cpu_seconds") if type(row.get("max_worker_cpu_seconds")) in (int,float) and math.isfinite(row["max_worker_cpu_seconds"]) else None))
    if len(seen)!=len(expected) or set(seen)!=set(expected):
        issues.append("missing or duplicate host")
    summary=None
    if not issues:
        totals={k:sum(hh["counts"][k] for hh in hosts) for k in COUNTS if k not in ("start_late_ns","drain_ns","max_dispatch_lag_ns")}
        summary=dict(totals, client_observed_goodput=totals["completed"]/duration,
                     **{f"p{p}_ms":percentile(hist,p) for p in (50,95,99)},
                     max_drain_ns=max(hh["counts"]["drain_ns"] for hh in hosts),
                     max_start_late_ns=max(hh["counts"]["start_late_ns"] for hh in hosts),
                     max_dispatch_lag_ns=max(hh["counts"]["max_dispatch_lag_ns"] for hh in hosts))
    return dict(consistency="invalid" if issues else "consistent", issues=issues, hosts=hosts,
                pooled_bins_10us=dict(sorted(hist.items())) if not issues else None, summary=summary)


def sample_differences(sample):
    i,m,a=(sample.get(k) for k in ("installed","merged","applied"))
    if not all(posint(v) for v in (i,m,a)):
        return None
    return dict(installed_minus_merged=i-m, merged_minus_applied=m-a, installed_minus_applied=i-a,
                next_logical_merge_slot=m+1, horizon=1000000,
                lane_limit=62500, horizon_uncertainty=True,
                note="asynchronous observed differences, not exact holes or simultaneous backlog")


class Archive:
    """Reject unsafe paths/types, duplicate members, and oversize text reads; never extract."""
    def __init__(self,path):
        self.tar=tarfile.open(path,"r:gz")
        self.members={}
        try:
            roots=set()
            for m in self.tar:
                p=PurePosixPath(m.name)
                require(not p.is_absolute() and ".." not in p.parts and p.parts and
                        (m.isfile() or m.isdir()) and "\\" not in m.name, "unsafe archive member")
                require(str(p) not in self.members,"duplicate archive member")
                roots.add(p.parts[0])
                self.members[str(p)]=m
            require(len(roots)==1,"expected exactly one archive root")
            self.root=next(iter(roots))
        except BaseException:
            self.tar.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.tar.close()

    def paths(self):
        return [p[len(self.root)+1:] for p in self.members if p.startswith(self.root+"/")]

    def text(self,path):
        m=self.members.get(self.root+"/"+path)
        require(m is not None and m.isfile() and m.size<=256*1024**2,"missing or oversized archive file")
        with self.tar.extractfile(m) as f:
            return f.read().decode("utf-8",errors="strict")

    def json(self,path):
        def unique(pairs):
            result={}
            for k,v in pairs:
                require(k not in result,"duplicate JSON key")
                result[k]=v
            return result
        return json.loads(self.text(path),object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))


def replay_summary(raw_files, manifest, topo):
    """Use the actual D summarizer on disposable copies, never on archived files.

    Reset controller/collection errors in the replay to expose raw contradictions;
    the original errors/cleanup/collection status remain separate eligibility gates.
    """
    from run import summarize_case
    from cluster import Topology
    restored=copy.deepcopy(manifest)
    for k in ("errors","collection_errors","cleanup_errors"):
        restored[k]=[]
    with tempfile.TemporaryDirectory(prefix="i12-replay-") as tmp:
        root=Path(tmp)
        result=root/"replay"
        result.mkdir()
        for name,contents in raw_files.items():
            p=root/name
            require(root in p.resolve().parents,"invalid raw path")
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(contents)
        row=summarize_case(Topology.from_doc(topo[0]),result,restored,root,{})
        profile={p.name:p.read_text() for p in result.glob("profile*") if p.is_file()}
    return row,restored,profile


def inspect(archive, plan):
    validation=[]
    missing=[]
    private={}
    raw_files={}
    profile_issues=[]
    sampler_cpus={}
    def note(ok,code):
        if not ok:
            validation.append(code)
    def get(path, kind="json"):
        try:
            value=getattr(archive,kind)(path)
            if kind=="text" and path.startswith("raw/"):
                raw_files[path]=value
            return value
        except (ValueError,KeyError,TypeError,UnicodeError,OSError):
            missing.append(path)
            return None
    manifests=[p for p in archive.paths() if p.count("/")==1 and p.endswith("/manifest.json")]
    require(len(manifests)==1,"expected one trial manifest")
    folder=manifests[0].rsplit("/",1)[0]
    manifest=get(manifests[0])
    require(isinstance(manifest,dict),"missing manifest")
    case=plan["case"]
    clients=client_ids(plan["requested_topology"])
    allocation=check_client_cores(clients,case["client_cores"])
    client_set={str(n) for n in clients}
    note(case["client_hosts"]==len(clients)
         and plan["roles"]==dict(controller=4,replicas=[1,2,3],clients=list(clients))
         and set(plan["client_plan"])==set(plan["client_targets"])==client_set,"planned client coverage")
    note(manifest.get("case")==case,"case differs from plan")
    note(manifest.get("client_plan")==plan["client_plan"],"client plan differs")
    note(manifest.get("client_targets")==plan["client_targets"],"target plan differs")
    trial=manifest.get("trial_id")
    require(isinstance(trial,str) and re.fullmatch(r"[a-f0-9]{32}",trial),"invalid trial id")
    start=manifest.get("start_ns")
    begin=start+(case["warmup_seconds"]+case["drain_gap_seconds"])*10**9 if posint(start) else None
    note(begin is not None,"missing shared epoch")
    source=get("source.json")
    suite=get("suite.json")
    topo=get("topology.json")
    inventory=get("inventory.json")
    # Informational only, not a measurement gate under D11.
    try:
        binaries=archive.json("binary-hashes.json")
    except (ValueError,KeyError,TypeError,OSError,UnicodeError):
        binaries=None
    requested=get("topology-requested.json")
    note(requested==[plan["requested_topology"]],"requested topology differs from plan")
    note(isinstance(source,dict) and source.get("commit")==PINS["upstream"] and source.get("controller")==4
         and source.get("clock_tolerance_ms")==100,"source identity")
    expected_suite=dict(read(GOLD/"cap128-only.json"), repetitions=1, seed=case["seed"],queue_capacity=65536,client_cores=allocation)
    note(suite==expected_suite,"resolved suite")
    note(isinstance(topo,list) and len(topo)==1 and topo[0].get("replicas")==[1,2,3] and topo[0].get("clients")==list(clients)
         and topo[0].get("controller_node_id")==4,"topology")
    if isinstance(topo,list) and len(topo)==1 and isinstance(requested,list) and len(requested)==1:
        t,q=topo[0],requested[0]
        note(all(t.get(k)==q.get(k) for k in ("replicas","clients","controller_node_id","peer_port","client_port","ssh_user")),"resolved topology role/ports")
        resolved={n["id"]:n for n in t["nodes"]}
        wanted={n["id"]:n for n in q["nodes"]}
        note(resolved.keys()==wanted.keys() and all(
             resolved[n].get("role")==v.get("role") and resolved[n].get("ssh_host")==v.get("ssh_host")
             and (v.get("tcp_ip")=="auto" or resolved[n].get("tcp_ip")==v.get("tcp_ip"))
             for n,v in wanted.items()),"resolved topology mapping")
    role_ids={"1","2","3"}|client_set
    expected_raw={f"raw/node-{n}/{trial}/"+("client" if n in client_set else "server") for n in role_ids}
    actual_raw={"/".join(p.split("/")[:4]) for p in archive.paths() if p.startswith("raw/") and len(p.split("/"))>=4}
    note(actual_raw==expected_raw,"raw participant paths")
    note(isinstance(inventory,dict) and set(inventory)==role_ids|{"4"},"inventory roles")
    if isinstance(inventory,dict) and all(isinstance(v,dict) for v in inventory.values()):
        boots=[v.get("boot_id") for v in inventory.values()]
        note(all(isinstance(b,str) and b for b in boots) and len(set(boots))==4+len(clients),"distinct boots")
        for n in role_ids|{"4"}:
            r=inventory.get(n,{})
            node=next((v for v in topo[0]["nodes"] if str(v["id"])==n),{}) if isinstance(topo,list) and topo else {}
            note(all(isinstance(r.get(k),str) and r[k] for k in ("hostname","cpu_info","uname","data_interface","data_link_type")),"hardware inventory "+n)
            note(bool(node) and r.get("tcp_ip")==node.get("tcp_ip") and r.get("ssh_host")==node.get("ssh_host"),"inventory mapping "+n)
            if n=="4":
                continue
            cpus=r.get("server_cpus" if n in {"1","2","3"} else "client_cpus")
            note(isinstance(cpus,list) and all(posint(v) for v in cpus) and len(cpus)==len(set(cpus))==(8 if n in {"1","2","3"} else allocation),"CPU placement "+n)
            if n in {"1","2","3"}:
                profile_cpus=r.get("profile_cpus")
                note(isinstance(profile_cpus,list) and len(profile_cpus)<=1 and all(posint(v) for v in profile_cpus)
                     and isinstance(cpus,list) and not set(profile_cpus)&set(cpus),"sampler allocation "+n)
                note(isinstance(r.get("rust"),str) and bool(r["rust"]),"toolchain "+n)
    for node in (1,2,3):
        get(f"build-{node}.log","text")
    bounds=manifest.get("clock_offset_bounds_ns")
    def bound_ok(b):
        return isinstance(b,list) and len(b)==2 and all(type(x) is int for x in b) and -100_000_000<=b[0]<=b[1]<=100_000_000
    note(isinstance(bounds,dict) and set(bounds)==role_ids and all(bound_ok(b) for b in bounds.values()),"clock offset bounds")
    initial=get("clock-preflight.json")
    note(isinstance(initial,dict) and set(initial)==client_set and all(bound_ok(b) for b in initial.values()),"preflight clock bounds")
    records=[]
    exits={}
    samples=[]
    role_configs={}
    role_commands={}
    cluster=get(folder+"/cluster.conf","text")
    cluster_id=None
    if isinstance(cluster,str):
        lines=cluster.splitlines()
        if len(lines)==5 and lines[0].isdigit() and lines[1].isdigit():
            cluster_id=int(lines[0])
            note(int(lines[1])==case["seed"],"cluster seed")
            if isinstance(topo,list) and topo and "nodes" in topo[0]:
                nodes={n["id"]:n for n in topo[0]["nodes"]}
                note(lines[2:]==[f"{nodes[n]['tcp_ip']}:{topo[0]['peer_port']} {nodes[n]['tcp_ip']}:{topo[0]['client_port']}" for n in (1,2,3)],"cluster endpoints")
        else:
            note(False,"cluster config format")
    remote_folder=manifest.get("remote_folder")
    note(isinstance(source,dict) and isinstance(source.get("remote_dir"),str) and remote_folder==source["remote_dir"]+"/runs/"+trial,"remote trial folder")
    for node in (1,2,3,*clients):
        role="client" if node>=6 else "server"
        path=f"raw/node-{node}/{trial}/{role}/"
        log=get(path+"node.log","text")
        exit_text=get(path+"exit","text")
        exits[str(node)]=int(exit_text.strip()) if isinstance(exit_text,str) and re.fullmatch(r"\d+\s*",exit_text) else None
        get(path+"pid","text")
        get(path+"launch","text")
        if isinstance(remote_folder,str) and isinstance(inventory,dict) and isinstance(source,dict):
            inv=inventory.get(str(node),{})
            root=source.get("remote_dir")
            base=remote_folder+"/"+role
            cpus=inv.get(role+"_cpus",[])
            if isinstance(root,str):
                argv=["taskset","-c",",".join(map(str,cpus))]
                if role=="client":
                    argv += ["python3",root+"/experiments/client.py",base+"/client.json",base+"/start.json"]
                else:
                    argv += ["env",*[f"{k}={v}" for k,v in plan["server_env"].items()],root+"/target/release/rabia-server",base+"/cluster.conf",str(node-1)]
                    profiler=["taskset","-c",",".join(map(str,inv["profile_cpus"]))] if inv.get("profile_cpus") else []
                    argv=profiler+["python3",root+"/experiments/profile_run.py",base]+argv
                role_commands[str(node)]=dict(reconstructed_argv=argv,watchdog_seconds=204,observed_argv=None)
        if role=="client":
            cfg=get(path+"client.json")
            gate=get(path+"start.json")
            role_configs[str(node)]=cfg
            offset,count=plan["client_plan"][str(node)]
            wanted=dict(case,node=node,trial_id=trial,offset=offset,clients=count,targets=plan["client_targets"][str(node)],
                        host_offer_rate=case["offered_ops_s"]*(offset+count)//case["total_clients"]-case["offered_ops_s"]*offset//case["total_clients"],
                        seed=case["seed"])
            note(isinstance(cfg,dict) and all(cfg.get(k)==v for k,v in wanted.items()),f"client config {node}")
            if isinstance(topo,list) and topo and isinstance(cfg,dict):
                nodes={n["id"]:n for n in topo[0]["nodes"]}
                note(cfg.get("addresses")==[[nodes[n]["tcp_ip"],topo[0]["client_port"]] for n in (1,2,3)],f"client addresses {node}")
            note(gate=={"start_ns":start},f"gate {node}")
            note(exits[str(node)]==0,f"client exit {node}")
            if log is not None:
                lines=[line[7:] for line in log.splitlines() if line.startswith("RESULT ")]
                if len(lines)==1:
                    try:
                        row=json.loads(lines[0])
                        note(isinstance(row,dict) and row.get("node")==node,f"RESULT node {node}")
                        records.append(row)
                    except ValueError:
                        validation.append(f"malformed RESULT {node}")
                else:
                    validation.append(f"missing or duplicate RESULT {node}")
                note("READY" in log.splitlines() and not any(l.startswith("ERROR ") for l in log.splitlines()),f"readiness/log {node}")
        else:
            conf=get(path+"cluster.conf","text")
            note(conf is not None and conf==cluster,f"cluster config {node}")
            gate=get(path+"profile-window.json")
            note(gate=={"begin_ns":begin,"duration_ns":case["duration_seconds"]*10**9},f"profile gate {node}")
            marker=get(path+"profile-complete","text")
            prof=get(path+"profile-threads.jsonl","text")
            if marker is None or prof is None or gate!={"begin_ns":begin,"duration_ns":case["duration_seconds"]*10**9}:
                profile_issues.append(f"node {node} missing profile files or gate")
            if prof is not None:
                try:
                    meta=json.loads(prof.splitlines()[0])
                    cpus=meta["sampler_cpus"]
                    inv=inventory.get(str(node),{}) if isinstance(inventory,dict) else {}
                    assigned=inv.get("profile_cpus",[])
                    if not (isinstance(cpus,list) and cpus and all(posint(v) for v in cpus)
                            and len(cpus)==len(set(cpus)) and (not assigned or cpus==assigned)):
                        profile_issues.append(f"node {node} sampler affinity")
                    else:
                        sampler_cpus[str(node)]=cpus
                except (ValueError,KeyError,TypeError,IndexError):
                    profile_issues.append(f"node {node} profile metadata")
            # D's profiler catches controlled SIGTERM and exits 0; an elapsed
            # watchdog (124), crash or missing exit is not a successful stop.
            note(exits[str(node)]==0,f"server exit {node}")
            if log is not None:
                note(not any(line.startswith("ERROR ") for line in log.splitlines()),f"server error {node}")
                for idx,line in enumerate(log.splitlines()):
                    if line.startswith("rabia_stats "):
                        v={k:int(n) for k,n in re.findall(r"(\w+)=(\d+)",line)}
                        note(v.get("replica")==node-1,f"sample replica {node}")
                        samples.append(dict(node=node,log_line=idx,sample_wall_ns=v.get("profile_unix_ns"),counters=v,differences=sample_differences(v)))
    replay,replay_manifest,replay_profiles=None,None,None
    try:
        replay,replay_manifest,replay_profiles=replay_summary(raw_files,manifest,topo)
        profile_issues += [e for e in replay_manifest["errors"] if "thread profile:" in e or "queue profile:" in e]
        if replay.get("status")=="OK" and manifest.get("summary",{}).get("status")=="OK":
            # Full recorded summary vs replay; numeric round-trip is lossless
            # for D's JSON; no attempt to authenticate the artifact.
            note(replay==manifest["summary"],"recorded upstream summary differs from replay")
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError,ZeroDivisionError,OverflowError) as exc:
        profile_issues.append("upstream replay unavailable")
        private["replay_exception"]=str(exc)
    copied=get(folder+"/client-results.json")
    note(copied==records,"raw RESULT differs from client-results")
    expected={int(n):v[1] for n,v in plan["client_plan"].items()}
    schedule={n:[r["measured_ops"] for r in plan["worker_schedule"] if r["node"]==n] for n in expected}
    report=reconcile(case,records,expected,trial,begin,schedule)
    # Preserve upstream verdict separately; no validity promotion based on summary.csv.
    failures={k:manifest.get(k) for k in ("errors","cleanup_errors","collection_errors")}
    upstream=manifest.get("summary",{}).get("status") if isinstance(manifest.get("summary"),dict) else None
    if upstream=="OK" and report["summary"] is not None:
        derived=report["summary"]
        u=manifest["summary"]
        for k in ("completed","reads","writes","late","rejected","unknown","unsent","pacing_missed","pool_missed","pre_send_failed","p50_ms","p95_ms","p99_ms"):
            note(k in u and u[k]==derived[k],f"upstream summary discrepancy {k}")
        rate=u.get("ops_per_second")
        note(type(rate) in (int,float) and math.isclose(rate,derived["client_observed_goodput"],rel_tol=1e-12),"upstream goodput discrepancy")
    replay_status=replay.get("status") if isinstance(replay,dict) else None
    profile_ok=not profile_issues and replay is not None
    private.update(replay_manifest=replay_manifest,replay_profiles=replay_profiles,profile_issues=profile_issues,
                   sampler_cpus=sampler_cpus,plan=plan,manifest=manifest,source=source,inventory=inventory,topology=topo,role_configs=role_configs,
                   exits=exits,binaries=binaries,missing_paths=missing,samples=samples,failures=failures,
                   role_commands=role_commands,cluster_id=cluster_id,trial_id=trial,
                   build_command=plan["build_command"],counter_ownership="installed: sum lane controller stats; merged: progress atomic; applied: application metric atomic; relaxed asynchronous reads")
    eligible=(upstream=="OK" and manifest.get("valid") is True and manifest.get("execution_complete") is True
              and report["consistency"]=="consistent" and not validation and not missing
              and replay_status=="OK" and profile_ok
              and all(v==[] for v in failures.values()))
    shared=dict(schema="i1.analysis.v2",upstream_verdict=upstream if upstream in ("OK","FAILED") else None,
                replay_verdict=replay_status,profile_completeness="complete" if profile_ok else "incomplete or unavailable",
                profile_issues=[e.split(":")[0] for e in profile_issues],
                independent=report, workload_fidelity="checks_passed" if not validation and not missing else "unestablished",
                fidelity_issues=validation, missing_observations=len(missing),
                upstream_failure_counts={k:len(v) if isinstance(v,list) else None for k,v in failures.items()},
                archival_candidate=eligible, E0_eligibility="pending matched pair" if eligible else "not established",
                case=case, block=plan["block"], proposed_order=plan["proposed_order"], proof=plan["proof"],
                trial_id=trial,cluster_id=cluster_id,execution_complete=manifest.get("execution_complete") is True,
                cleanup_success=failures["cleanup_errors"]==[],collection_success=failures["collection_errors"]==[] and not missing,
                warm_residual=None, clean_final_snapshot=None,
                clock_bounds_ns=bounds if isinstance(bounds,dict) and set(bounds)==role_ids and all(bound_ok(b) for b in bounds.values()) else None,
                exits=exits, binary_hashes=binaries if isinstance(binaries,dict) and all(k in ("1","2","3") and isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) for k,v in binaries.items()) else None,
                sample_differences=[dict(node=s["node"],log_line=s["log_line"],sample_wall_ns=s["sample_wall_ns"],
                                         differences=s["differences"]) for s in samples],
                observation_note="received/enqueued application bytes, not NIC; observed success, not validated KV behavior")
    return private,shared


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--infra-revision",required=True,help="declared analysis revision")
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--plan",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    require(a.archive.resolve()!=a.out.resolve(),"output must differ from raw")
    a.out.mkdir(parents=True,mode=0o700)
    verify(a.donor.resolve())
    sys.path.insert(0,str(a.donor.resolve()/"experiments"))
    try:
        with Archive(a.archive) as archive:
            private,shared=inspect(archive,read(a.plan))
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError,tarfile.TarError,OSError) as e:
        private=dict(error=str(e))
        shared=dict(schema="i1.analysis.v2",upstream_verdict=None,independent=dict(consistency="unestablished"),
                    workload_fidelity="unestablished", archival_candidate=False,E0_eligibility="not established")
    private.update(archive_path=str(a.archive.resolve()),plan_path=str(a.plan.resolve()),analysis_revision=a.infra_revision)
    shared["analysis_revision"]=a.infra_revision
    write(a.out/"private.json",private)
    write(a.out/"shareable.json",shared)
    print(shared["E0_eligibility"])
    return 0 if shared["archival_candidate"] else 1


if __name__=="__main__":
    raise SystemExit(main())
