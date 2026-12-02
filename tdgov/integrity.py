"""Integrity of the desired state (drift class D5, design requirement DR7).

Drift detectors compare the deployed infrastructure with a recorded desired
state and assume that this desired state is trustworthy. An actor who can
rewrite the baseline's history, redirect the approved-baseline pointer, replay
an older baseline, or edit the IaC state file can make a drifted environment
look compliant. This module checks the desired state itself before an audit
trusts it:

* ``approval signatures``: every approval is an Ed25519 signature by a
  registered approver over (change request, bundle digest, base digest). A
  writer with ledger credentials cannot forge approvals for other people.
* ``baseline chain``: every record in the history of the approved-baseline
  pointer must have consecutive versions, link to its predecessor, and be
  backed by a change request whose base is that predecessor and whose
  approvals satisfy the approval policy. This detects unapproved pointers,
  replays of older baselines and forks.
* ``state binding``: after each approved deployment, the SHA-256 of the IaC
  state is recorded in the ledger. An audit compares the current state with
  the last recorded digest, so a state file edited to hide drift is detected.

Ledger-level integrity (modification, truncation, rewrite of the ledger
itself) is handled by the ledger backends (``Ledger.verify``).
"""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path


class SignatureError(Exception):
    pass


# --------------------------------------------------------------- signatures


def approval_message(cr_id: str, digest: str, base_digest: str | None, approver: str) -> bytes:
    """Canonical bytes an approver signs. Binding the base digest prevents
    replaying an approval against a different predecessor baseline."""
    body = {"cr_id": cr_id, "digest": digest, "base_digest": base_digest, "approver": approver,
            "purpose": "tdgov-approval-v1"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def _crypto():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise SignatureError("signed approvals need the 'cryptography' package: pip install 'tdgov[signing]'") from exc
    return serialization, Ed25519PrivateKey, Ed25519PublicKey


def generate_keypair(private_path: str | Path) -> str:
    """Write a new Ed25519 private key (raw, base64) and return the public key (base64)."""
    serialization, Priv, _ = _crypto()
    key = Priv.generate()
    raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                            serialization.NoEncryption())
    p = Path(private_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(base64.b64encode(raw).decode() + "\n")
    p.chmod(0o600)
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(pub).decode()


def sign(private_key_b64: str, message: bytes) -> str:
    _, Priv, _ = _crypto()
    key = Priv.from_private_bytes(base64.b64decode(private_key_b64.strip()))
    return base64.b64encode(key.sign(message)).decode()


def verify_signature(public_key_b64: str | None, message: bytes, signature_b64: str | None) -> bool:
    if not public_key_b64 or not signature_b64:
        return False
    _, _, Pub = _crypto()
    try:
        Pub.from_public_bytes(base64.b64decode(public_key_b64)).verify(base64.b64decode(signature_b64), message)
        return True
    except Exception:
        return False


# ------------------------------------------------------------- state binding


def state_digest(state_bytes: bytes | str | None) -> str | None:
    """Digest of an IaC state document, insensitive to JSON formatting."""
    if state_bytes in (None, b"", ""):
        return None
    if isinstance(state_bytes, str):
        state_bytes = state_bytes.encode()
    try:
        canon = json.dumps(json.loads(state_bytes), sort_keys=True, separators=(",", ":")).encode()
    except json.JSONDecodeError:
        canon = state_bytes
    return hashlib.sha256(canon).hexdigest()


# ------------------------------------------------------------------- checks


@dataclass
class IntegrityFinding:
    check: str  # ledger | baseline-chain | approval | state
    detail: str

    def to_dict(self) -> dict:
        return {"check": self.check, "detail": self.detail}


def check_baseline_chain(gov) -> list[IntegrityFinding]:
    """Verify every approved-baseline record against change requests and approvals."""
    findings: list[IntegrityFinding] = []
    history = gov.baseline_history()
    prev = None
    for i, b in enumerate(history, start=1):
        tag = f"approved record #{i} (v{b.get('version')}, {str(b.get('digest'))[:12]})"
        if b.get("version") != i:
            findings.append(IntegrityFinding("baseline-chain", f"{tag}: expected version {i}"))
        if b.get("previous_digest") != (prev["digest"] if prev else None):
            findings.append(IntegrityFinding("baseline-chain", f"{tag}: does not extend the previous baseline"))
        try:
            cr = gov.get_cr(b["cr_id"])
        except Exception:
            findings.append(IntegrityFinding("baseline-chain", f"{tag}: change request {b.get('cr_id')} not found"))
            prev = b
            continue
        if cr["digest"] != b["digest"]:
            findings.append(IntegrityFinding("baseline-chain", f"{tag}: digest differs from {cr['cr_id']}"))
        if cr.get("base_digest") != (prev["digest"] if prev else None):
            findings.append(IntegrityFinding("baseline-chain",
                                             f"{tag}: {cr['cr_id']} was approved against a different predecessor "
                                             "(replay of an older baseline?)"))
        decision = gov.evaluate(b["cr_id"])
        if not decision["satisfied"]:
            findings.append(IntegrityFinding("approval", f"{tag}: approval policy not satisfied by valid approvals "
                                                         f"(valid: {decision['approvers'] or 'none'}, "
                                                         f"missing roles: {decision['missing_roles']})"))
        prev = b
    return findings


def check_state(gov, current_state: bytes | str | None) -> list[IntegrityFinding]:
    recorded = gov.recorded_state()
    if recorded is None:
        return []
    current = state_digest(current_state)
    if current != recorded["digest"]:
        return [IntegrityFinding("state", f"IaC state digest {str(current)[:12]} differs from the digest recorded "
                                          f"after the last approved deployment ({recorded['digest'][:12]}, "
                                          f"baseline v{recorded.get('baseline_version')})")]
    return []


def check_integrity(gov, current_state: bytes | str | None = None, include_state: bool = True) -> list[IntegrityFinding]:
    """All desired-state checks, in the order an audit runs them."""
    try:
        gov.ledger.verify()
    except Exception as exc:
        # A broken ledger makes every later check meaningless.
        return [IntegrityFinding("ledger", str(exc))]
    findings = check_baseline_chain(gov)
    if include_state:
        findings += check_state(gov, current_state)
    return findings
