import json

import pytest

from tdgov import canonical
from tdgov.governance import GovernanceError
from tdgov.integrity import check_integrity, generate_keypair, state_digest
from tdgov.ledger import FileLedger, VerificationError


@pytest.fixture
def keys(cfg, tmp_path):
    out = {}
    for a in cfg.approvers:
        path = tmp_path / f"{a.id}.key"
        a.public_key = generate_keypair(path)
        out[a.id] = path.read_text().strip()
    cfg.approval.require_signatures = True
    return out


def _baseline(gov, bp, keys, msg="init"):
    cr = gov.submit(canonical.bundle(bp), author="dave", message=msg)
    gov.approve(cr["cr_id"], "alice", signing_key=keys["alice"])
    gov.approve(cr["cr_id"], "bob", signing_key=keys["bob"])
    return cr


def _edit(bp, text):
    (bp / "variables.tf").write_text((bp / "variables.tf").read_text() + f"\n# {text}\n")


def test_clean_history_has_no_findings(gov, blueprint_dir, keys):
    _baseline(gov, blueprint_dir, keys)
    _edit(blueprint_dir, "v2")
    _baseline(gov, blueprint_dir, keys, "v2")
    assert check_integrity(gov, include_state=False) == []


def test_unsigned_or_wrong_key_rejected(gov, blueprint_dir, keys):
    cr = gov.submit(canonical.bundle(blueprint_dir), author="dave", message="x")
    with pytest.raises(GovernanceError):
        gov.approve(cr["cr_id"], "alice")
    with pytest.raises(GovernanceError):
        gov.approve(cr["cr_id"], "alice", signing_key=keys["bob"])


def test_forged_approvals_and_pointer_detected(gov, blueprint_dir, keys):
    _baseline(gov, blueprint_dir, keys)
    _edit(blueprint_dir, "unapproved")
    b = canonical.bundle(blueprint_dir)
    cr = gov.submit(b, author="mallory", message="sneaky")
    for who, role in (("alice", "compliance"), ("bob", "infrastructure")):  # no valid signatures
        gov.ledger.put_json(gov._k("approval", cr["cr_id"], who),
                            {"cr_id": cr["cr_id"], "approver": who, "role": role, "decision": "approve",
                             "digest": b.digest, "base_digest": cr["base_digest"], "signature": "AAAA"})
    prev = gov.approved_baseline()
    gov.ledger.put_json(gov._k("approved"), {"version": 2, "digest": b.digest, "cr_id": cr["cr_id"],
                                             "previous_digest": prev["digest"], "approvers": ["alice", "bob"]})
    found = check_integrity(gov, include_state=False)
    assert any(f.check == "approval" for f in found)


def test_replayed_baseline_detected(gov, blueprint_dir, keys):
    _baseline(gov, blueprint_dir, keys)
    v1 = gov.approved_baseline()
    _edit(blueprint_dir, "v2")
    _baseline(gov, blueprint_dir, keys, "v2")
    v2 = gov.approved_baseline()
    gov.ledger.put_json(gov._k("approved"), {**v1, "version": 3, "previous_digest": v2["digest"]})
    found = check_integrity(gov, include_state=False)
    assert any("different predecessor" in f.detail for f in found)


def test_state_binding(gov, blueprint_dir, keys):
    _baseline(gov, blueprint_dir, keys)
    gov.record_state(state_digest('{"serial": 3}'), 1, "pipeline")
    assert check_integrity(gov, '{ "serial" : 3 }') == []  # formatting-insensitive
    assert [f.check for f in check_integrity(gov, '{"serial": 3, "x": 1}')] == ["state"]


def test_full_rewrite_and_rollback_detected_with_trusted_state(tmp_path):
    path, trusted = tmp_path / "l.jsonl", tmp_path / "trusted.json"
    led = FileLedger(path, trusted)
    for i in range(5):
        led.put(f"k{i}", f"v{i}".encode())
    good = path.read_text()
    # Attacker rewrites value of entry 2 and recomputes the entire chain.
    entries = [json.loads(x) for x in good.splitlines()]
    entries[1]["value"] = "dGFtcGVyZWQ="
    prev = FileLedger.GENESIS
    for e in entries:
        e["prev"] = prev
        e["hash"] = FileLedger._entry_hash(e)
        prev = e["hash"]
    path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in entries))
    assert FileLedger(path).verify()  # internally consistent: undetectable without a trusted state
    with pytest.raises(VerificationError, match="rewritten"):
        led.verify()
    # Rollback (truncation to an earlier, consistent prefix).
    path.write_text("".join(good.splitlines(keepends=True)[:3]))
    with pytest.raises(VerificationError, match="truncated"):
        led.verify()
