"""Thin wrapper around the Terraform (or OpenTofu) CLI.

Drift detection relies on Terraform's machine-readable UI (``-json``):

* ``plan -refresh-only`` emits ``resource_drift`` messages for managed
  resources whose real-world attributes differ from the recorded state
  (e.g. a VM resized through the Proxmox UI).
* a normal ``plan`` emits ``planned_change`` messages when the approved
  configuration and the state diverge.

``-detailed-exitcode`` returns 0 (no changes), 1 (error) or 2 (changes).

Providers sometimes read back an unset attribute as an empty value (``null`` in
state, ``[]`` after refresh). Terraform reports that as a ``resource_drift``
although nothing changed. Refresh-only plans are therefore re-read with
``terraform show -json`` and compared attribute by attribute, treating ``null``,
``[]``, ``{}`` and ``""`` as equal (:func:`changed_paths`). Drift entries
without a real difference are moved to ``PlanResult.suppressed_drift`` and
reported, never silently dropped.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


class TerraformError(Exception):
    def __init__(self, message: str, stderr: str = "", diagnostics: list | None = None):
        super().__init__(message)
        self.stderr = stderr
        self.diagnostics = diagnostics or []


@dataclass
class PlanResult:
    exit_code: int
    drift: list[dict] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)
    diagnostics: list[dict] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    suppressed_drift: list[dict] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return self.exit_code == 2


def parse_json_stream(stdout: str) -> PlanResult:
    """Parse the JSON-lines output of ``terraform plan -json``."""
    res = PlanResult(exit_code=0)
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = msg.get("type")
        change = msg.get("change") or {}
        resource = change.get("resource") or {}
        if kind == "resource_drift":
            res.drift.append({"address": resource.get("addr"), "action": change.get("action"),
                              "resource_type": resource.get("resource_type")})
        elif kind == "planned_change":
            res.changes.append({"address": resource.get("addr"), "action": change.get("action"),
                                "resource_type": resource.get("resource_type"),
                                "reason": change.get("reason")})
        elif kind == "change_summary":
            res.summary = msg.get("changes") or {}
        elif kind == "diagnostic":
            d = msg.get("diagnostic") or {}
            res.diagnostics.append({"severity": d.get("severity"), "summary": d.get("summary"),
                                    "detail": d.get("detail")})
    return res





def _normalize(value):
    """Map semantically empty values (null, "", [], {}) to None, recursively."""
    if isinstance(value, dict):
        value = {k: _normalize(v) for k, v in value.items()}
        value = {k: v for k, v in value.items() if v is not None}
        return value or None
    if isinstance(value, list):
        value = [_normalize(v) for v in value]
        return value or None
    if value == "":
        return None
    return value


def changed_paths(before, after, prefix: str = "") -> list[str]:
    """Attribute paths whose values differ after normalisation (see module docstring)."""
    b, a = _normalize(before), _normalize(after)
    if b == a:
        return []
    if isinstance(b, dict) and isinstance(a, dict):
        out: list[str] = []
        for k in sorted(set(b) | set(a)):
            out += changed_paths(b.get(k), a.get(k), f"{prefix}.{k}" if prefix else k)
        return out
    if isinstance(b, list) and isinstance(a, list) and len(b) == len(a):
        out = []
        for i, (x, y) in enumerate(zip(b, a)):
            out += changed_paths(x, y, f"{prefix}[{i}]")
        return out
    return [prefix or "(resource)"]


def refine_drift(drift: list[dict], plan_json: dict) -> tuple[list[dict], list[dict]]:
    """Split stream-reported drift into (real, suppressed) using the saved plan's before/after."""
    detail = {}
    for rd in plan_json.get("resource_drift", []) or []:
        ch = rd.get("change") or {}
        detail[rd.get("address")] = changed_paths(ch.get("before"), ch.get("after"))
    real, suppressed = [], []
    for d in drift:
        paths = detail.get(d.get("address"))
        if paths is None or paths:            # unknown detail: keep (fail safe)
            real.append({**d, "attributes": (paths or [])[:20]})
        else:
            suppressed.append(d)
    return real, suppressed


class Terraform:
    def __init__(self, workdir: str | Path, binary: str = "terraform", env: dict | None = None):
        self.workdir = Path(workdir)
        self.binary = binary
        self.env = {**os.environ, "TF_IN_AUTOMATION": "1", "TF_INPUT": "0", **(env or {})}

    def run(self, *args: str, check: bool = True, ok_codes=(0,)) -> subprocess.CompletedProcess:
        proc = subprocess.run([self.binary, *args], cwd=self.workdir, env=self.env,
                              capture_output=True, text=True)
        if check and proc.returncode not in ok_codes:
            raise TerraformError(f"terraform {' '.join(args[:1])} failed (exit {proc.returncode})",
                                 stderr=proc.stderr[-4000:],
                                 diagnostics=parse_json_stream(proc.stdout).diagnostics)
        return proc

    def init(self, backend_config: dict | None = None, backend: bool = True) -> None:
        args = ["init", "-input=false", "-no-color"]
        if not backend:
            args.append("-backend=false")
        for k, v in (backend_config or {}).items():
            args.append(f"-backend-config={k}={v}")
        self.run(*args)

    def fmt_check(self) -> list[str]:
        proc = self.run("fmt", "-check", "-recursive", "-list=true", check=False)
        return [line for line in proc.stdout.splitlines() if line.strip()] if proc.returncode != 0 else []

    def validate(self) -> dict:
        proc = self.run("validate", "-json", "-no-color", check=False)
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise TerraformError("terraform validate produced no JSON", stderr=proc.stderr) from exc
        return out

    def plan(self, out: str | None = None, var_file: str | None = None, refresh_only: bool = False,
             extra: tuple[str, ...] = ()) -> PlanResult:
        args = ["plan", "-input=false", "-no-color", "-json", "-detailed-exitcode", "-lock-timeout=60s"]
        if refresh_only:
            args.append("-refresh-only")
        if out:
            args.append(f"-out={out}")
        if var_file:
            args.append(f"-var-file={var_file}")
        args.extend(extra)
        if refresh_only and not out:
            out = ".tdgov-refresh.tfplan"
            args.append(f"-out={out}")
        proc = self.run(*args, ok_codes=(0, 2))
        res = parse_json_stream(proc.stdout)
        res.exit_code = proc.returncode
        if refresh_only and res.drift:
            res.drift, res.suppressed_drift = refine_drift(res.drift, self.show_json(out))
            if not res.drift and not res.changes:
                res.exit_code = 0
        return res

    def show_json(self, planfile: str | None = None) -> dict:
        args = ["show", "-json", "-no-color"] + ([planfile] if planfile else [])
        return json.loads(self.run(*args).stdout or "{}")

    def state_pull(self) -> str:
        """Current state document from the configured backend ('' if none)."""
        return self.run("state", "pull").stdout

    def apply(self, planfile: str) -> str:
        return self.run("apply", "-input=false", "-no-color", "-auto-approve", planfile).stdout


def managed_vm_ids(state_json: dict) -> set[int]:
    """VM IDs of Proxmox VMs recorded in the Terraform state."""
    ids: set[int] = set()

    def walk(module: dict):
        for r in module.get("resources", []):
            if r.get("type") == "proxmox_virtual_environment_vm":
                vm_id = (r.get("values") or {}).get("vm_id")
                if vm_id is not None:
                    ids.add(int(vm_id))
        for child in module.get("child_modules", []):
            walk(child)

    walk((state_json.get("values") or {}).get("root_module") or {})
    return ids
