#!/usr/bin/env python3
"""PI convenience: local clones, host mapping, frozen plan and Bash session file.

No SSH, host installation, remote build, provisioning or live workload.
This script is read from the guide branch; trials use the accepted I1.3 SHA.
"""
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

INFRA = "268271c89441c23e61ff0fc24321bd1d51b8f7e6"
DONOR = "b0b058dc8ae3227ba235836b41edb1a4f4905053"
ROLES = {1: "replica", 2: "replica", 3: "replica", 4: "controller",
         6: "client", 7: "client", 8: "client"}


def checkout(path, url, revision, branch=None):
    if not path.exists():
        args = ["git", "clone"]
        if branch:
            args += ["--branch", branch]
        subprocess.run(args+[url, str(path)], check=True)
    top = subprocess.check_output(["git", "-C", str(path), "rev-parse", "--show-toplevel"], text=True).strip()
    if Path(top).resolve() != path.resolve():
        raise ValueError(f"Not a standalone checkout: {path}")
    if subprocess.check_output(["git", "-C", str(path), "status", "--porcelain", "--untracked-files=all"], text=True):
        raise ValueError(f"Checkout is not clean: {path}; choose a different --sources directory")
    if subprocess.run(["git", "-C", str(path), "cat-file", "-e", revision + "^{commit}"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["git", "-C", str(path), "fetch", "origin", revision], check=True)
    subprocess.run(["git", "-C", str(path), "checkout", "--detach", revision], check=True)


def parse_mapping(lines, user):
    nodes = {}
    for line in lines:
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        if len(fields) != 3:
            raise ValueError("Expected: logical_id management_ssh_host experiment_ipv4")
        node, host, address = fields
        if not node.isdecimal() or int(node) not in ROLES or int(node) in nodes:
            raise ValueError(f"Invalid or duplicate node ID: {node}")
        node = int(node)
        if host.startswith("REPLACE_") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
            raise ValueError(f"Enter actual management SSH hostname for node {node}")
        ip = ipaddress.IPv4Address(address)
        if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local:
            raise ValueError(f"Use actual experiment LAN IPv4 for node {node}")
        nodes[node] = dict(id=node, role=ROLES[node], ssh_host=host, tcp_ip=str(ip))
    if set(nodes) != set(ROLES):
        raise ValueError("Exactly seven logical IDs required: 1 2 3 4 6 7 8")
    return dict(nodes=[nodes[n] for n in ROLES], replicas=[1, 2, 3], clients=[6, 7, 8],
                controller_node_id=4, ssh_user=user, peer_port=7000, client_port=8000)


def prompt_mapping():
    print("Enter the management SSH hostname and actual experiment LAN IPv4 for each node.")
    print("Example only: node1.example.org 10.10.1.1 (do not copy an example hostname).")
    print("Logical node 4 must be THIS controller; use the actual six other SSH hosts.")
    lines = []
    for node, role in ROLES.items():
        line = input(f"Node {node} ({role}) SSH_HOST LAN_IP: ").strip()
        lines.append(f"{node} {line}")
    return lines


def write_env(path, variables):
    # Source only this locally generated private Bash file; quote every value.
    with path.open("x") as f:
        f.write("# PI-only private session environment. Source in Bash.\n")
        f.write("umask 077\nexport PYTHONDONTWRITEBYTECODE=1 LC_ALL=C\n")
        for key, value in variables.items():
            f.write(f"{key}={shlex.quote(str(value))}\n")
        f.write('PI=(python3 -B "$C/pi_stage.py" --pi-execute --donor "$D" --work "$PRIVATE" '
                '--topology "$TOPO" --infra-revision "$INFRA_REV" --ssh-user "$SSH_USER")\n')
        f.write('if [ -n "$IDENTITY" ]; then PI+=(--identity "$IDENTITY"); fi\n')
        f.write('B0=(--plan-dir "$PRIVATE/block0")\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", type=Path, default=Path.home()/"smr-i13-sources")
    p.add_argument("--session-env", type=Path, default=Path.home()/"i13-pilot.env")
    p.add_argument("--host-map", type=Path, help="existing private 7-row 'ID SSH_HOST LAN_IP' file")
    p.add_argument("--ssh-user", default=getpass.getuser())
    p.add_argument("--identity", type=Path, help="existing authorized controller-local private key path; optional")
    a = p.parse_args()
    if sys.version_info < (3, 11):
        raise ValueError("Install Python >=3.11 before running")
    if os.geteuid() == 0:
        raise ValueError("Run as your normal CloudLab user, not root")
    if not a.ssh_user or a.ssh_user.startswith("-") or any(c.isspace() for c in a.ssh_user):
        raise ValueError("Invalid SSH username")
    os.umask(0o077)
    sys.dont_write_bytecode = True
    source_root = a.sources.expanduser().resolve()
    session_env = a.session_env.expanduser().absolute()
    if session_env.exists() or session_env.is_symlink():
        raise ValueError(f"Session file already exists: {session_env}; use another --session-env, never overwrite")
    if source_root == session_env or source_root in session_env.parents:
        raise ValueError("Keep the session environment outside source checkouts")
    identity = a.identity.expanduser().resolve() if a.identity else None
    if identity and not identity.is_file():
        raise ValueError(f"Key path not found: {identity}")
    source_root.mkdir(parents=True, exist_ok=True)
    d, s = source_root/"rabia-rs", source_root/"smr-rs"
    print("Preparing pinned source checkouts (local only) ...", flush=True)
    checkout(d, "https://github.com/ltseng3/rabia-rs.git", DONOR)
    checkout(s, "https://github.com/ltseng3/smr-rs.git", INFRA, "infra/i1-pilot")
    c = s/"experiments/compat"
    for path in (d/"experiments/cluster.py", c/"plan.py", c/"pi_stage.py"):
        if not path.is_file():
            raise ValueError(f"Missing pinned source: {path}")

    # Explicit path to the cloned donor; never require a caller's PYTHONPATH.
    sys.path.insert(0, str(d/"experiments"))
    from cluster import Topology

    lines = a.host_map.expanduser().read_text().splitlines() if a.host_map else prompt_mapping()
    doc = parse_mapping(lines, a.ssh_user)
    Topology.from_doc(doc)
    # One local output directory per attempt; no reuse/overwrite.
    private = Path(tempfile.mkdtemp(prefix="i13-pilot.", dir=Path.home())).resolve()
    print(f"Private session: {private}", flush=True)
    host_map, topo = private/"hosts.txt", private/"topology.json"
    host_map.write_text("\n".join(lines)+"\n")
    topo.write_text(json.dumps(doc, indent=2)+"\n")
    subprocess.run([sys.executable, "-B", str(c/"plan.py"), "--donor", str(d),
                    "--topology", str(topo), "--block", "0", "--out", str(private/"block0")],
                   check=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    variables = dict(D=d, S=s, C=c, PRIVATE=private, HOST_MAP=host_map, TOPO=topo,
                     SSH_USER=a.ssh_user, IDENTITY=identity or "", INFRA_REV=INFRA, DONOR_REV=DONOR)
    write_env(private/"session.env", variables)
    write_env(session_env, variables)
    print("\nLocal preparation complete; no remote hosts contacted and no experiment started.")
    print(f"Open/review the topology: python3 -m json.tool {shlex.quote(str(topo))}")
    print("In Bash, load your session with:\n  source "+shlex.quote(str(session_env)))
    print('Next (only after reviewing the mapping/SSH prerequisites):\n  "${PI[@]}" setup "${B0[@]}" --allow-setup')


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, subprocess.CalledProcessError) as exc:
        print(f"Preparation stopped: {exc}", file=sys.stderr)
        sys.exit(1)
