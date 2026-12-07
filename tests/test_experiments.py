import csv

from experiments.analyze import class_table, drift_table, wilson
from experiments.drift_injection.inject import _set_nic_field
from experiments.drift_injection.run_experiment import FIELDS, matches
from tdgov.audit import AuditResult


def test_set_nic_field():
    nic = "virtio=BC:24:11:AA:BB:CC,bridge=vmbr1,firewall=1"
    assert _set_nic_field(nic, "bridge", "vmbr0") == "virtio=BC:24:11:AA:BB:CC,bridge=vmbr0,firewall=1"
    assert _set_nic_field(nic, "tag", "20").endswith(",tag=20")


def test_matches():
    res = AuditResult(started_at="t", drift=[{"address": "proxmox_virtual_environment_vm.db"}],
                      unmanaged=[{"vmid": 9150}])
    assert matches({"expected": "drift", "target_address": "proxmox_virtual_environment_vm.db"}, res)
    assert not matches({"expected": "drift", "target_address": "proxmox_virtual_environment_vm.lb"}, res)
    assert matches({"expected": "unmanaged", "params": {"vmid": 9150}}, res)


def test_drift_table(tmp_path):
    path = tmp_path / "r.csv"
    rows = [
        {"scenario": "S1", "expected": "drift", "outcome": "detected", "latency_s": "70", "audit_duration_s": "8",
         "audit_cpu_s": "2", "recovered": "True"},
        {"scenario": "S1", "expected": "drift", "outcome": "missed", "latency_s": "", "audit_duration_s": "8",
         "audit_cpu_s": "2", "recovered": "True"},
        {"scenario": "C0", "expected": "none", "outcome": "true-negative", "latency_s": "", "audit_duration_s": "7",
         "audit_cpu_s": "2", "recovered": "True"},
    ]
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**{f: "" for f in FIELDS}, **r})
    table = drift_table(str(path))
    assert "| S1 | drift | 2 | 1/2 (50%)" in table
    assert "Overall detection rate (detectable scenarios): 1/2 = 50.0%" in table
    assert "False-positive rate (control and blind-spot scenarios): 0/1 = 0.0%" in table


def test_wilson_and_class_table(tmp_path):
    lo, hi = wilson(10, 10)
    assert 0.69 < lo < 0.73 and hi == 1.0
    path = tmp_path / "r.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for i in range(4):
            w.writerow({**{f: "" for f in FIELDS}, "treatment": "tdgov", "drift_class": "D1",
                        "outcome": "detected" if i else "missed", "latency_s": "60"})
    assert "| tdgov | D1 | 4 | 3 detected | 75%" in class_table(str(path))


def test_refresh_only_baseline(cfg):
    from experiments.drift_injection.baselines import refresh_only_audit
    from tdgov.terraform import PlanResult

    class FakeTF:
        def __init__(self, workdir, binary="terraform", env=None):
            self.workdir = workdir

        def init(self, backend_config=None, backend=True):
            assert (self.workdir / "main.tf").exists()

        def plan(self, refresh_only=False, **kw):
            assert refresh_only
            return PlanResult(exit_code=2, drift=[{"address": "x", "action": "update"}])

    res = refresh_only_audit(cfg, terraform_cls=FakeTF)
    assert res.status == "drift" and res.unmanaged == [] and res.integrity == []


def test_g5_signed_approval_tags():
    """G5 detects every attack on approvals and history, but not an edited IaC state (A3)."""
    import shutil

    import pytest

    from experiments.tampering.run_tampering import run_one

    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen not available")
    outcomes = {a: run_one(a, "G5")["outcome"] for a in ("A0", "A3", "A6", "A7")}
    assert outcomes == {"A0": "true-negative", "A3": "false-negative",
                        "A6": "true-positive", "A7": "true-positive"}
