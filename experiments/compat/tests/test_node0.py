"""Offline only. Use donor dry runs and simulated stage outputs, never SSH or apt."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

C = Path(__file__).resolve().parents[1]
D = Path(os.environ["I1_DONOR"]).resolve()
sys.path[:0] = [str(C), str(D / "experiments")]
import prepare_fresh_pilot as pilot
from cluster import Topology
import pi_stage
from plan import plan, role_check


class Controller(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "smr-pilot"
        self.root.mkdir()
        self.enterContext(patch.multiple(pilot, ROOT=self.root, C=C, D=D))
        self.enterContext(patch.object(pilot, "sources"))
        self.enterContext(patch.object(pilot.socket, "gethostname", return_value="node0.example"))

    def test_controller_address(self):
        for name, ip, flags, valid in (("node0.example", "10.10.1.1", ["UP"], True),
                                       ("node0", "10.10.1.1", [], False),
                                       ("node0", "10.10.1.4", ["UP"], False),
                                       ("node3", "10.10.1.1", ["UP"], False)):
            interfaces = [dict(flags=flags, addr_info=[dict(local=ip)])]
            with self.subTest(name=name, ip=ip, flags=flags), patch.object(pilot.socket, "gethostname", return_value=name), \
                    patch.object(subprocess, "check_output", return_value=json.dumps(interfaces)):
                if valid:
                    pilot.check_controller()
                else:
                    self.assertRaises(ValueError, pilot.check_controller)
        pilot.sources.assert_not_called()

    def test_profile_and_upstream_dry_runs(self):
        for bad in [4, 8]:
            self.assertRaises(ValueError, pilot.topology, bad, "pi")
        for n in (5, 6, 7):
            path = self.root / f"nodes-{n}.json"
            path.write_text(json.dumps(pilot.topology(n, "pi")))
            topo = Topology.load(path)
            self.assertEqual(topo.by_id(topo.controller_node_id).tcp_ip, "10.10.1.1")
            self.assertEqual([topo.by_id(i).ssh_host for i in topo.replicas],
                             ["10.10.1.2", "10.10.1.3", "10.10.1.4"])
            self.assertEqual([topo.by_id(i).tcp_ip for i in topo.clients],
                             [f"10.10.1.{i}" for i in range(5, n + 1)])
            if n == 7:
                role_check(topo)
                plan(D, self.root / "matched", 0, path)
            else:
                self.assertRaises(ValueError, role_check, topo)
            for mode in ("--setup", "--preflight-only", "--smoke"):
                output = subprocess.check_output([sys.executable, "-B", "experiments/run.py",
                    "--dry-run", mode, "--topology", path, "--suite", C / "golden/cap128-only.json",
                    "--repetitions", "1"], cwd=D, text=True)
                case, = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
                self.assertEqual(case["client_hosts"], n - 4)
                if mode == "--smoke":
                    self.assertEqual((case["total_clients"], case["duration_seconds"]), (2*(n-4), 3))

    def simulate(self, fail=False):
        original = pi_stage.run_stage
        self.enterContext(patch("plan.git_revision"))
        self.enterContext(patch("plan.verify"))
        calls = []

        def controller(argv, **kwargs):
            calls.append(argv)
            run = Path(argv[argv.index("--out") + 1])
            run.mkdir()
            if fail:
                kwargs["stdout"].write("simulated SSH permission denied\n")
                return 255
            if "--smoke" in argv:
                data = json.dumps(dict(valid=True, execution_complete=True, summary=dict(status="OK"),
                                       errors=[], cleanup_errors=[], collection_errors=[])).encode()
                info = tarfile.TarInfo("run/trial/manifest.json")
                info.size = len(data)
                with tarfile.open(run.with_suffix(".tar.gz"), "w:gz") as archive:
                    archive.addfile(info, io.BytesIO(data))
            else:
                for name in ("source", "topology", "inventory", "clock-preflight"):
                    (run / f"{name}.json").write_text("{}")
            return 0

        self.enterContext(patch.object(pi_stage, "run_stage", side_effect=lambda *a: original(*a, call=controller)))
        self.enterContext(patch.object(pilot, "check_controller"))
        self.enterContext(patch.object(os, "geteuid", return_value=1000))
        self.enterContext(patch.object(os, "umask"))
        self.enterContext(patch.dict(os.environ, {"PYTHONPATH": "/wrong", "TOPO": "", "D": ""}))
        return calls

    def invoke(self, *argv):
        with patch.object(sys, "argv", ["pilot.py", *argv]):
            pilot.main()

    def test_one_setup_then_explicit_smoke(self):
        calls = self.simulate()
        self.invoke("setup", "5")
        self.assertEqual(len(calls), 2)
        self.assertIn("--setup", calls[0])
        self.assertIn("--preflight-only", calls[1])
        self.invoke("smoke")
        self.assertIn("--smoke", calls[2])
        self.assertTrue((self.root / "current/smoke/SUCCESS").exists())
        for args in [("baseline",), ("calibrate", "650000"), ("e0", "0", "A"), ("pair", "0")]:
            with self.assertRaisesRegex(ValueError, "seven"):
                self.invoke(*args)
        self.assertEqual(len(calls), 3)

    def test_failed_setup_stops_and_preserves(self):
        calls = self.simulate(fail=True)
        with self.assertRaisesRegex(ValueError, "setup did not pass"):
            self.invoke("setup", "6")
        old = (self.root / "current").resolve()
        self.assertFalse((old / "preflight").exists())
        self.assertTrue((old / "BLOCKED").is_dir())
        self.assertRaises(ValueError, self.invoke, "smoke")
        self.assertRaises(ValueError, self.invoke, "setup", "6")
        self.assertEqual(len(calls), 1)
        self.assertRaises(ValueError, self.invoke, "setup", "6", "--new")
        self.assertNotEqual((self.root / "current").resolve(), old)
        self.assertIn("permission denied", (old / "setup/controller.log").read_text())

    def test_matched_uses_frozen_cli(self):
        self.simulate()
        with patch.object(pilot, "run_script") as runner:
            self.invoke("setup", "7")
            self.assertEqual([call.args[0].name for call in runner.call_args_list],
                             ["plan.py", "plan.py", "pi_stage.py", "pi_stage.py"])
            self.assertIn("--allow-setup", runner.call_args_list[2].args)
            self.assertIn("preflight", runner.call_args_list[3].args)
            self.invoke("e0", "1", "A-prime")
            self.assertEqual(runner.call_args.args[-3:],
                             ((self.root / "current").resolve() / "block1", "--arm", "A-prime"))
