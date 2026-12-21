#!/usr/bin/env python3
"""PI launcher for the node0 CloudLab profile. Only 'setup' installs packages."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile

INFRA = "6a9d3082d56d6da96ff91d6856c527d3d60ca02f"
DONOR = "b0b058dc8ae3227ba235836b41edb1a4f4905053"
ROOT = Path.home() / "smr-pilot"
S = ROOT / "sources/smr-rs"
D = ROOT / "sources/rabia-rs"
C = S / "experiments/compat"


def topology(count, user):
    if count not in (5, 6, 7):
        raise ValueError("Use 5, 6 or 7 nodes, including node0")
    # Frozen I1.3 uses logical controller 4 and clients 6/7/8.
    ids = (4, 1, 2, 3, 6, 7, 8)[:count]
    nodes = []
    for physical, logical in enumerate(ids):
        ip = f"10.10.1.{physical + 1}"
        role = "controller" if physical == 0 else "replica" if physical < 4 else "client"
        nodes.append(dict(id=logical, role=role, ssh_host=ip, tcp_ip=ip))
    return dict(nodes=nodes, replicas=[1, 2, 3], clients=list(ids[4:]),
                controller_node_id=4, ssh_user=user, peer_port=7000, client_port=8000)


def check_controller():
    name = socket.gethostname().split(".")[0]
    if name != "node0":
        raise ValueError(f"Logged into {name}. Use the node0 SSH command from this reservation.")
    interfaces = json.loads(subprocess.check_output(["ip", "-j", "address"]))
    if not any(a.get("local") == "10.10.1.1" for dev in interfaces if "UP" in dev.get("flags", [])
               for a in dev.get("addr_info", [])):
        raise ValueError("node0 needs 10.10.1.1 on an UP interface. Check the profile LAN.")


def sources():
    if not (shutil.which("git") and shutil.which("ssh") and Path("/etc/ssl/certs/ca-certificates.crt").is_file()):
        apt = ["sudo", "-n", "env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "DPkg::Lock::Timeout=120"]
        subprocess.run(apt + ["update"], check=True)
        subprocess.run(apt + ["install", "-y", "git", "openssh-client", "ca-certificates"], check=True)
    S.parent.mkdir(exist_ok=True)
    for root, rev in ((S, INFRA), (D, DONOR)):
        if root.exists():
            git = ["git", "-C", str(root)]
            if subprocess.check_output(git + ["status", "--porcelain", "--untracked-files=all"], text=True):
                raise ValueError(f"Local checkout is not clean: {root}")
            if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != rev:
                subprocess.run(git + ["fetch", "origin", rev], check=True)
                subprocess.run(git + ["checkout", "--detach", rev], check=True)
            continue
        print(f"Cloning {root.name} ...", flush=True)
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            checkout = Path(tmp) / root.name
            branch = ["--branch", "infra/i1-pilot"] if root == S else []
            subprocess.run(["git", "clone", *branch, f"https://github.com/ltseng3/{root.name}.git", checkout], check=True)
            subprocess.run(["git", "-C", checkout, "checkout", "--detach", rev], check=True)
            checkout.rename(root)


def start(count, user, fresh, client_cores=6):
    if client_cores == 12 and count != 5:
        raise ValueError("The twelve-core diagnostic is only for five nodes")
    current = ROOT / "current"
    if current.exists() and not fresh:
        raise ValueError(f"Session exists at {current.resolve()}. Inspect it first. "
                         f"After confirming all jobs have stopped, use setup {count} --new for a fresh attempt.")
    if current.exists() and not current.is_symlink():
        raise ValueError(f"Expected a session link at {current}. Leaving it alone.")
    doc = topology(count, user)
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=runs, prefix=f"n{count}-" if client_cores==6 else f"n{count}-c{client_cores}-"))
    (work / "topology.json").write_text(json.dumps(doc, indent=2) + "\n")
    (work / "infra-revision").write_text(INFRA + "\n")
    shutil.copyfile(__file__, work / "pilot.py")
    link = work / "next"
    link.symlink_to(work)
    link.replace(current)
    print(f"Session {work}; {client_cores} driver cores per client host", flush=True)
    for i, node in enumerate(doc["nodes"]):
        print(f"  node{i}  {node['tcp_ip']}  {node['role']}  (logical ID {node['id']})", flush=True)
    sources()
    for block in (0, 1):
        run_script(C / "plan.py", "--donor", D, "--topology", work / "topology.json",
                   "--block", str(block), "--out", work / f"block{block}", "--client-cores", str(client_cores))
    return work


def run_script(script, *args):
    # The pinned entry points import their sibling Python files.
    subprocess.run([sys.executable, "-B", script, *args], check=True)


def stage(work, action, user, block=0, extra=()):
    doc = json.loads((work / "topology.json").read_text())
    count = len(doc["nodes"])
    if doc != topology(count, user):
        raise ValueError("Unexpected topology or login. Check the current session.")
    if not (work / "infra-revision").is_file() or (work / "infra-revision").read_text().strip() != INFRA:
        raise ValueError(f"Session uses an older launcher. After confirming all jobs stopped, run setup {count} --new.")
    if (work / "BLOCKED").exists():
        raise ValueError(f"Previous stage incomplete. Inspect {work}/BLOCKED/attempt and logs.")
    if action in ("setup", "preflight", "smoke"):
        print(f"Running {action}. Log: {work / action / 'controller.log'}", flush=True)
    if action == "pair":
        order = json.loads((work / f"block{block}/planned.json").read_text())["proposed_order"]
        run_script(C / "pair.py", *(work / f"e0-b{block}-{arm}" for arm in order),
                   "--out", work / f"pair{block}.json")
    else:
        run_script(C / "pi_stage.py", action, "--pi-execute", "--donor", D, "--work", work,
                   "--topology", work / "topology.json", "--infra-revision", INFRA, "--ssh-user", user,
                   "--plan-dir", work / f"block{block}", *(["--allow-setup"] if action == "setup" else []), *extra)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    setup = commands.add_parser("setup", help="install missing prerequisites on all nodes and preflight")
    setup.add_argument("nodes", type=int, choices=(5, 6, 7))
    setup.add_argument("--client-cores",type=int,choices=(6,12),default=6,help="12 for the five-node client-capacity diagnostic")
    setup.add_argument("--new", action="store_true", help="start a new session, keeping the old one")
    commands.add_parser("smoke")
    commands.add_parser("baseline")
    cal = commands.add_parser("calibrate")
    cal.add_argument("rate", choices=("650000", "1000000", "1300000"))
    for action in ("e0", "pair"):
        cmd = commands.add_parser(action)
        cmd.add_argument("block", type=int, choices=(0, 1))
        if action == "e0":
            cmd.add_argument("arm", choices=("A", "A-prime"))
    a = p.parse_args()
    if sys.version_info < (3, 11) or os.geteuid() == 0:
        raise ValueError("Use Python 3.11+ as your normal CloudLab user on node0")
    user = pwd.getpwuid(os.getuid()).pw_name
    os.umask(0o077)
    sys.dont_write_bytecode = True
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    os.environ.pop("PYTHONPATH", None)
    check_controller()
    ROOT.mkdir(exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another pilot command is running on node0")
        if a.action == "setup":
            work = start(a.nodes, user, a.new, a.client_cores)
            stage(work, "setup", user)
            stage(work, "preflight", user)
            print(f"Setup and preflight passed. Review the map and {work / 'preflight/run/inventory.json'}.")
            print("Next: python3 ~/smr-pilot/pilot.py smoke")
            return
        work = (ROOT / "current").resolve()
        if not (work / "topology.json").is_file():
            raise ValueError("No session found. Run setup first.")
        extra = ()
        if a.action == "calibrate":
            extra = ("--rate", a.rate)
        if a.action == "e0":
            extra = ("--arm", a.arm)
        stage(work, a.action, user, getattr(a, "block", 0), extra)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, subprocess.CalledProcessError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        marker = ROOT / "current/BLOCKED/attempt"
        if marker.is_file():
            log = Path(marker.read_text().strip()) / "controller.log"
            if log.is_file():
                print(f"Last lines of {log}", file=sys.stderr)
                print("\n".join(log.read_text(errors="replace").splitlines()[-12:]), file=sys.stderr)
        sys.exit(1)
