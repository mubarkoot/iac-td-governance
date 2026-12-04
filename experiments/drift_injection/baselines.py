"""Baseline treatment T1 for Experiment 1: common drift-detection practice.

A scheduled ``terraform plan -refresh-only`` run (for example from a CI job)
against the version-controlled working copy of the blueprint. Unlike the
framework's audit it does not verify the desired state (no ledger, approvals
or state binding), does not compare the approved configuration with the
state, and does not scan for unmanaged resources. It reuses the same Terraform
wrapper and state backend so that the comparison isolates the governance
mechanisms rather than tooling differences.
"""

from __future__ import annotations

import os
import resource
import shutil
import tempfile
import time
from pathlib import Path

from tdgov import secrets as secrets_mod
from tdgov.audit import AuditResult, _copy_tfvars
from tdgov.governance import now_iso
from tdgov.terraform import Terraform, TerraformError


def refresh_only_audit(cfg, terraform_cls=Terraform) -> AuditResult:
    res = AuditResult(started_at=now_iso())
    t0 = time.monotonic()
    ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    secrets: dict[str, str] = {}
    tmp = Path(tempfile.mkdtemp(prefix="tdgov-t1-"))
    try:
        shutil.copytree(cfg.resolve(cfg.blueprint_dir), tmp / "bp")
        wd = tmp / "bp"
        lock = os.environ.get("TDGOV_T1_LOCKFILE")  # pin provider versions like the tdgov audit's working copy
        if lock and not (wd / ".terraform.lock.hcl").exists():
            shutil.copy(lock, wd / ".terraform.lock.hcl")
        _copy_tfvars(cfg, wd)
        secrets = secrets_mod.resolve(cfg)
        tf = terraform_cls(wd, cfg.terraform_bin, env=secrets_mod.as_tf_env(secrets))
        tf.init(backend_config={k: str(cfg.resolve(v)) if k == "path" else v for k, v in cfg.backend_config.items()})
        plan = tf.plan(refresh_only=True)
        res.drift = plan.drift
        res.suppressed_drift = getattr(plan, "suppressed_drift", [])
        res.status = "drift" if res.drift else "compliant"
        res.classification = "unexpected" if res.drift else "none"
    except TerraformError as exc:
        res.error = secrets_mod.redact(f"{exc}\n{exc.stderr}", secrets)
    except Exception as exc:
        res.error = secrets_mod.redact(str(exc), secrets)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        res.child_cpu_s = round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 3)
        res.child_max_rss_kb = int(ru1.ru_maxrss)
        res.duration_s = round(time.monotonic() - t0, 3)
        res.finished_at = now_iso()
    return res
