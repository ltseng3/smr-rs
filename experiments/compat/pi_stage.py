"""PI-only one-stage runner: fresh attempt, receipt, log, and stop on failure."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from plan import HERE, PINS, git_revision, read, require, verify
from check import Archive


def publish(path,value,*,initial=False):
    # Exclusive initial receipt; only our own receipt is updated atomically.
    dest=path if initial else path.with_suffix(".tmp")
    with dest.open("x") as f:
        json.dump(value,f,indent=2)
        f.write("\n")
    if not initial:
        dest.replace(path)


def run_stage(a, planned, suite, topology, call=subprocess.call):
    """One explicit stage. The only live execution is through the supplied call."""
    w=a.work.resolve()
    stage=a.stage
    block=planned["block"]
    allocation=suite.get("client_cores",6)
    require(stage!="setup" or a.allow_setup,"setup requires explicit --allow-setup")
    require(not (w/"BLOCKED").exists(),"session running or failed; PI must inspect/resolve before further host actions")
    name=stage
    if stage=="calibrate":
        name=f"cal-{a.rate}-d{a.driver_cores}-r{a.responders}-delay{a.delay_us}-slow{a.slow_us}"
    if stage=="e0":
        require(a.arm in planned["proposed_order"],"E0 arm")
        name=f"e0-b{block}-{a.arm}"
    else:
        require(a.arm is None,"arm only for E0")
    prerequisites={"setup":[], "preflight":[], "smoke":["preflight"], "calibrate":["preflight","smoke"],
                   "baseline":["preflight","smoke",*[f"cal-{rate}-d{allocation}-r8-delay0-slow0" for rate in (650000,1000000,1300000)]],
                   "e0":["baseline"]}
    require(stage in prerequisites,"stage")
    if stage in ("setup","preflight","smoke","calibrate","baseline"):
        require(block==0,"initial stages use block 0")
    if stage=="setup":
        require(not (w/"preflight").exists(),"setup belongs before preflight in a new session")
    if stage not in ("setup","preflight"):
        require((w/"preflight/suite.json").is_file() and read(w/"preflight/suite.json").get("client_cores",6)==allocation,"session client CPU allocation differs from preflight or missing")
        require((w/"preflight/topology.json").is_file() and read(w/"preflight/topology.json")==topology,"session topology differs from preflight or missing")
    for earlier in prerequisites[stage]:
        require((w/earlier/"SUCCESS").is_file(),"required earlier stage incomplete: "+earlier)
    if stage=="e0" and a.arm==planned["proposed_order"][1]:
        require((w/f"e0-b{block}-{planned['proposed_order'][0]}"/"SUCCESS").is_file(),"first arm not successful")
    attempt=w/name
    require(not attempt.exists(),"attempt already exists; never overwrite")
    w.mkdir(parents=True,exist_ok=True)
    lock=w/"BLOCKED"
    lock.mkdir()  # also prevents concurrent stages in this session
    (lock/"attempt").write_text(str(attempt)+"\n")
    attempt.mkdir(mode=0o700)
    run_dir=attempt/"run"
    archive=attempt/"run.tar.gz"
    plan_path=attempt/"plan.json"
    suite_path=attempt/"suite.json"
    topo_path=attempt/"topology.json"
    for p,obj in ((plan_path,planned),(suite_path,suite),(topo_path,topology)):
        publish(p,obj,initial=True)

    common=[sys.executable,"-B",str(a.donor/"experiments/run.py"),"--topology",str(topo_path),
            "--suite",str(suite_path),"--repetitions","1","--clock-tolerance-ms","100","--ssh-user",a.ssh_user]
    if stage=="calibrate":
        argv=[sys.executable,"-B",str(HERE/"calibrate.py"),"--pi-execute","--donor",str(a.donor),
              "--preflight",str(w/"preflight/run"),"--ssh-user",a.ssh_user,"--rate",str(a.rate),
              "--driver-cores",str(a.driver_cores),"--responders",str(a.responders),"--delay-us",str(a.delay_us),"--slow-us",str(a.slow_us)]
    else:
        argv=common+({"setup":["--setup"],"preflight":["--preflight-only"],"smoke":["--smoke"]}.get(stage,[]))
    if a.identity:
        argv+=["--identity",str(a.identity)]
    argv+=["--out",str(run_dir)]
    receipt=dict(stage=stage,arm=a.arm,block=block,argv=argv,server_revision=PINS["upstream"],
                 infra_revision=a.infra_revision,controller_python=sys.version.split()[0],
                 run_dir=str(run_dir),archive_path=str(archive),begin_ns=None,end_ns=None,exit=None,analysis_exit=None)
    rp=attempt/"invocation.json"
    ok=False
    try:
        receipt["begin_ns"]=time.time_ns()
        publish(rp,receipt,initial=True)
        with (attempt/"controller.log").open("x") as log:
            receipt["exit"]=call(argv,cwd=a.donor,stdout=log,stderr=subprocess.STDOUT)
        receipt["end_ns"]=time.time_ns()
        # Publish completed invocation before offline analysis. Failed
        # controller outputs can still be analyzed if an archive exists.
        publish(rp,receipt)
        if stage in ("baseline","e0") and archive.is_file():
            analysis=[sys.executable,"-B",str(HERE/"check.py"),"--donor",str(a.donor),"--infra-revision",a.infra_revision,
                      "--archive",str(archive),"--plan",str(plan_path),"--out",str(attempt/"analysis")]
            with (attempt/"analysis.log").open("x") as log:
                receipt["analysis_exit"]=call(analysis,cwd=a.donor,stdout=log,stderr=subprocess.STDOUT)
            publish(rp,receipt)
        ok=receipt["exit"]==0
        if stage in ("baseline","e0"):
            ok=ok and receipt["analysis_exit"]==0 and read(attempt/"analysis/shareable.json").get("archival_candidate") is True
        elif stage=="smoke" and ok:
            with Archive(archive) as ar:
                names=[n for n in ar.paths() if n.count("/")==1 and n.endswith("/manifest.json")]
                require(len(names)==1,"smoke manifest")
                m=ar.json(names[0])
                ok=m.get("valid") is True and m.get("execution_complete") is True and m.get("summary",{}).get("status")=="OK" and all(m.get(k)==[] for k in ("errors","collection_errors","cleanup_errors"))
        elif stage=="calibrate" and ok:
            m=read(run_dir/"manifest.json")
            ok=all(m.get(k) is True for k in ("execution_complete","cleanup_success","collection_success","measurement_valid"))
        elif stage in ("setup","preflight") and ok:
            ok=all((run_dir/p).is_file() for p in ("source.json","topology.json","inventory.json","clock-preflight.json"))
        if ok:
            (attempt/"SUCCESS").touch(exist_ok=False)
            (lock/"attempt").unlink()
            lock.rmdir()
            print("Stage passed:",attempt)
            return 0
    except Exception as exc:
        # Initial receipt failure means no command was started. Keep the
        # original receipt (if any), log and BLOCKED marker; no retry.
        print("Stage error:",exc,file=sys.stderr)
        try:
            publish(attempt/"stage-error.json",dict(error=str(exc),receipt=receipt),initial=True)
        except OSError:
            pass
    print("STOP: failed or incomplete stage. Retain",attempt,"and",lock,file=sys.stderr)
    return 1


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=("setup","preflight","smoke","calibrate","baseline","e0"))
    p.add_argument("--pi-execute",action="store_true",required=True)
    p.add_argument("--allow-setup",action="store_true")
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--topology",type=Path,required=True)
    p.add_argument("--plan-dir",type=Path,required=True)
    p.add_argument("--infra-revision",required=True)
    p.add_argument("--ssh-user",required=True)
    p.add_argument("--identity",type=Path)
    p.add_argument("--arm",choices=("A","A-prime"))
    p.add_argument("--rate",type=int,default=1300000)
    p.add_argument("--driver-cores",type=int,help="defaults to the planned client allocation")
    p.add_argument("--responders",type=int,default=8)
    p.add_argument("--delay-us",type=int,default=0)
    p.add_argument("--slow-us",type=int,default=0)
    a=p.parse_args()
    a.donor=a.donor.resolve()
    a.work=a.work.resolve()
    infra=HERE.parents[1]
    verify(a.donor,checkout=True)
    require(len(a.infra_revision)==40,"supply exact reviewed Infra commit")
    git_revision(infra,a.infra_revision)
    require(all(root not in path.parents and path!=root for root in (a.donor,infra)
                for path in (a.work,a.topology.resolve(),a.plan_dir.resolve())),"private inputs/outputs must be outside checkouts")
    planned=read(a.plan_dir/"planned.json")
    suite=read(a.plan_dir/"suite.json")
    sys.path.insert(0,str(a.donor/"experiments"))
    from cluster import Topology
    from run import cases
    import dataclasses
    from plan import role_check, check_client_cores
    topo=Topology.load(a.topology)
    check_client_cores(role_check(topo),suite["client_cores"])
    topology=json.loads(json.dumps(dataclasses.asdict(topo)))
    require(topology==planned["requested_topology"],"topology changed after planning")
    require(planned["schema"]=="i1.plan.v2" and planned["server"]==PINS["upstream"] and
            cases(dict(suite,repetitions=1),topo)==[planned["case"]],"plan/suite differs")
    if a.stage=="calibrate":
        from calibrate import settings
        if a.driver_cores is None:
            a.driver_cores=suite["client_cores"]
        require(a.driver_cores<=suite["client_cores"],"driver cores exceed planned client allocation")
        settings(a)
    return run_stage(a,planned,suite,topology)


if __name__=="__main__":
    raise SystemExit(main())
