"""Offline E0 gate: ordinary trial records, not deployment authentication."""
import argparse
import json
import math
from pathlib import Path
from plan import PINS, read, client_ids, check_client_cores
from check import Archive, posint




def compare(a,b):
    issues=[]
    def test(ok,reason):
        if not ok:
            issues.append(reason)
    arms=[]
    for label,d in (("first",a),("second",b)):
        try:
            x=read(d/"analysis/shareable.json")
            p=read(d/"analysis/private.json")
            o=read(d/"invocation.json")
            planned=read(d/"plan.json")
            clients=client_ids(planned["requested_topology"])
            allocation=check_client_cores(clients,planned["case"]["client_cores"])
            client_set={str(n) for n in clients}
            hosts={"1","2","3","4"}|client_set
            m=p["manifest"]
            trial=m["trial_id"]
            raw=d/"run.tar.gz"
            # Ordinary path and ID association; no digest or file identity proof.
            with Archive(raw) as ar:
                names=[n for n in ar.paths() if n.count("/")==1 and n.endswith("/manifest.json")]
                test(len(names)==1 and ar.json(names[0])==m,label+" raw manifest")
                if len(names)==1:
                    conf=ar.text(names[0].rsplit("/",1)[0]+"/cluster.conf").splitlines()
                    test(int(conf[0])==p.get("cluster_id") and int(conf[1])==m["case"]["seed"],label+" raw cluster/seed")
                test(ar.json("source.json")==p["source"] and ar.json("inventory.json")==p["inventory"]
                     and ar.json("topology.json")==p["topology"],label+" raw run records")
            test(o["stage"]=="e0",label+" invocation stage")
            for field,step in (("exit","controller execution"),("analysis_exit","analysis execution")):
                value=o.get(field)
                if type(value) is not int or value!=0:
                    observed=json.dumps(value) if field in o else "missing"
                    issues.append(f"{label} arm {o.get('arm')} trial {trial}: {step} "
                                  f"(invocation.{field}) expected integer zero, got {observed}")
            # Compare paths as originally recorded, not their current absolute
            # location: the PI may copy the private session to another machine.
            recorded_run=Path(o["run_dir"])
            recorded_attempt=recorded_run.parent
            test(recorded_run.is_absolute() and recorded_run.name=="run"
                 and o.get("archive_path")==p.get("archive_path")==str(recorded_attempt/"run.tar.gz")
                 and p.get("plan_path")==str(recorded_attempt/"plan.json"),label+" paths")
            argv=o["argv"]
            test(argv.count("--out")==1 and argv[argv.index("--out")+1]==o["run_dir"]
                 and argv.count("--suite")==1 and argv[argv.index("--suite")+1]==str(recorded_attempt/"suite.json")
                 and argv.count("--topology")==1 and argv[argv.index("--topology")+1]==str(recorded_attempt/"topology.json"),label+" invocation paths")
            begin,end=o.get("begin_ns"),o.get("end_ns")
            epoch=m.get("start_ns")
            test(all(posint(v) and v>0 for v in (begin,end,epoch)) and begin<=epoch<epoch+14*10**9<=end,label+" invocation times")
            test(o.get("infra_revision") and o["infra_revision"]==x.get("analysis_revision")==p.get("analysis_revision"),label+" analysis revision")
            test(o.get("server_revision")==PINS["upstream"]==p["source"].get("commit"),label+" source revision")
            test(planned==p.get("plan") and planned["case"]==m.get("case")==x.get("case")
                 and planned["block"]==x.get("block")==o.get("block")
                 and planned["proposed_order"]==x.get("proposed_order"),label+" plan/workload")
            test(planned["case"]["client_hosts"]==len(clients)
                 and planned["roles"]==dict(controller=4,replicas=[1,2,3],clients=list(clients))
                 and set(p["role_configs"])==client_set,label+" client coverage")
            test(bool(trial) and trial==p.get("trial_id")==x.get("trial_id")
                 and all(p["role_configs"][n].get("trial_id")==trial for n in client_set)
                 and p.get("cluster_id") is not None and p["cluster_id"]==x.get("cluster_id"),label+" trial identities")
            test(x.get("archival_candidate") is True and x.get("upstream_verdict")==x.get("replay_verdict")=="OK"
                 and x.get("profile_completeness")=="complete" and x.get("independent",{}).get("consistency")=="consistent"
                 and all(x.get(k) is True for k in ("execution_complete","cleanup_success","collection_success"))
                 and m.get("valid") is True and m.get("execution_complete") is True
                 and all(m.get(k)==[] for k in ("errors","collection_errors","cleanup_errors")),label+" measurement/collection")
            summary=x["independent"]["summary"]
            test(isinstance(summary,dict) and posint(summary.get("completed"))
                 and summary.get("client_observed_goodput")==summary["completed"]/planned["case"]["duration_seconds"],label+" summary")
            test(all(k in summary and k in m["summary"] and summary[k]==m["summary"][k]
                     for k in ("completed","late","rejected","unknown","unsent","p50_ms","p95_ms","p99_ms"))
                 and math.isclose(summary["client_observed_goodput"],m["summary"]["ops_per_second"],rel_tol=1e-12),label+" recorded summary")
            test(set(p["inventory"])==hosts and set(p["sampler_cpus"])=={"1","2","3"},label+" inventory and sampler coverage")
            for n in hosts:
                inv=p["inventory"][n]
                test(all(isinstance(inv.get(k),str) and inv[k] for k in ("hostname","boot_id","cpu_info","uname","tcp_ip","ssh_host","data_interface","data_link_type")),label+" host "+n)
                if n in {"1","2","3"}:
                    test(len(inv.get("server_cpus",[]))==8 and isinstance(inv.get("profile_cpus"),list) and bool(inv.get("rust")),label+" replica placement "+n)
                if n in client_set:
                    test(len(inv.get("client_cpus",[]))==allocation,label+" client placement "+n)
            arms.append((x,p,o,planned))
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            issues.append(label+" missing or malformed essential record ("+type(exc).__name__+")")
    summaries=[x[0]["independent"]["summary"] for x in arms]
    if len(arms)==2 and not issues:
        x,px,ox,pl=arms[0]
        y,py,oy,pr=arms[1]
        test(pl==pr,"same planned configuration/seed")
        test(ox["infra_revision"]==oy["infra_revision"],"same analysis revision")
        test(x["trial_id"]!=y["trial_id"] and x["cluster_id"]!=y["cluster_id"],"distinct trials/clusters")
        test(ox["run_dir"]!=oy["run_dir"] and px["manifest"]["remote_folder"]!=py["manifest"]["remote_folder"],"distinct run paths")
        test([ox["arm"],oy["arm"]]==pl["proposed_order"] and posint(ox.get("end_ns")) and posint(oy.get("begin_ns"))
             and ox["end_ns"]<=oy["begin_ns"],"recorded order and non-overlap")
        test(px["topology"]==py["topology"] and px["sampler_cpus"]==py["sampler_cpus"],"same topology and sampler placement")
        # Compare the actual placements only if both plans describe the
        # same participants. A different client count is a different E0 block.
        client_set={str(n) for n in client_ids(pl["requested_topology"])}
        for n in sorted(set(px["inventory"]) & set(py["inventory"])):
            fields=("hostname","boot_id","tcp_ip","ssh_host","data_interface","data_link_type","uname")
            if n in {"1","2","3"}:
                fields+=("server_cpus","profile_cpus","rust")
            if n in client_set:
                fields+=("client_cpus",)
            test(all(px["inventory"][n].get(k)==py["inventory"][n].get(k) for k in fields),"host placement "+n)
    ratio=None
    if not issues and len(summaries)==2 and all(s["client_observed_goodput"]>0 for s in summaries):
        ratio=summaries[1]["client_observed_goodput"]/summaries[0]["client_observed_goodput"]
    return dict(schema="i1.e0-pair.v2",block=arms[0][0]["block"] if arms else None,
                actual_order=[r[2]["arm"] for r in arms],trial_ids=[r[0]["trial_id"] for r in arms],
                issues=issues,matching_gate="matched; PI reporting policy pending" if not issues else "not established",
                arm_summaries=summaries,ratio_second_over_first=ratio)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("first",type=Path)
    p.add_argument("second",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        result=compare(a.first.resolve(),a.second.resolve())
    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):
        result=dict(schema="i1.e0-pair.v2",matching_gate="not established",issues=["missing or malformed paired evidence"])
    with a.out.open("x") as f:
        json.dump(result,f,indent=2)
        f.write("\n")
    print(result["matching_gate"])
    raise SystemExit(int(bool(result["issues"])))
