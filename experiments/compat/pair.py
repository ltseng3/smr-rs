"""Offline E0 pairing gate. Does not choose scientific thresholds or exclude failures."""
import argparse
from pathlib import Path
from plan import read,write


def compare(a,b):
    issues=[]
    def test(ok,reason):
        if not ok:
            issues.append(reason)
    x,y=[read(d/"shareable.json") for d in (a,b)]
    px,py=[read(d/"private.json") for d in (a,b)]
    ox,oy=[read(d/"invocation.json") for d in (a,b)]
    hx,hy=[read(d/"host"/"private-host-fingerprints.json") for d in (a,b)]
    test(x.get("archival_candidate") and y.get("archival_candidate"),"archive candidate")
    test(x.get("case")==y.get("case") and x.get("block")==y.get("block"),"case/seed/block")
    test(x.get("raw_sha256")!=y.get("raw_sha256"),"distinct raw artifacts")
    test(px.get("trial_id") is not None and py.get("trial_id") is not None and px["trial_id"]!=py["trial_id"],"distinct trials")
    test(px.get("cluster_id") is not None and py.get("cluster_id") is not None and px["cluster_id"]!=py["cluster_id"],"distinct clusters")
    test(ox.get("exit")==oy.get("exit")==0,"controller exits")
    test([ox.get("arm"),oy.get("arm")]==x.get("proposed_order") and ox.get("end_ns",0)<=oy.get("begin_ns",0),"actual order")
    test(px.get("topology") is not None and px.get("topology")==py.get("topology"),"same role mapping")
    test(x.get("binary_hashes") is not None and x.get("binary_hashes")==y.get("binary_hashes"),"per-host binary identity")
    for n in ("1","2","3","4","6","7","8"):
        u,v=hx.get(n,{}),hy.get(n,{})
        for field in ("boot_id","python","executable_sha256","stdlib_sha256","env","sys_path"):
            test(field in u and field in v and u[field]==v[field],f"host {n} {field}")
        ix,iy=px.get("inventory") or {},py.get("inventory") or {}
        for field in ("boot_id","server_cpus","client_cpus","profile_cpus","rust","cpu_info","data_interface"):
            test(ix.get(n,{}).get(field)==iy.get(n,{}).get(field),f"host {n} placement {field}")
        if n!="4":
            test(u.get("matches_pin") is True and v.get("matches_pin") is True,f"host {n} staged files")
        if n in ("1","2","3"):
            test(u.get("binary_sha256")==v.get("binary_sha256")== (x.get("binary_hashes") or {}).get(n) and u.get("binary_sha256") is not None,f"host {n} binary postcheck")
    sx=x.get("independent",{}).get("summary") or {}
    sy=y.get("independent",{}).get("summary") or {}
    return dict(schema="i1.e0-pair.v1",block=x.get("block"),actual_order=[ox.get("arm"),oy.get("arm")],
                arm_raw_sha256=[x.get("raw_sha256"),y.get("raw_sha256")],issues=issues,
                matching_gate="passed; PI comparison policy and calibration pending" if not issues else "not established",
                arm_summaries=[sx,sy], ratio_second_over_first=(sy["client_observed_goodput"]/sx["client_observed_goodput"]
                    if not issues and sx.get("client_observed_goodput",0)>0 and sy.get("client_observed_goodput",0)>0 else None))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("first",type=Path)
    p.add_argument("second",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        result=compare(a.first,a.second)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        result=dict(schema="i1.e0-pair.v1",matching_gate="not established",issues=["missing or malformed paired evidence"])
    with a.out.open("x") as f:
        import json
        json.dump(result,f,indent=2)
        f.write("\n")
    print(result["matching_gate"])
    raise SystemExit(int(bool(result["issues"])))
