"""Experiment 2: integrity of the desired state (RQ3, drift class D5).

Runs executable attack scenarios against eight verifiers and records whether
each verifier detects the manipulation before an audit trusts the baseline.
No cloud provider is needed: Git baselines use real Git repositories with SSH
commit signing, and tdgov baselines use the governance code shipped in this
repository (file ledger, signed approvals, baseline chain, state binding).

Verifiers
    G1  Git, protected branch: the auditor fetches the branch head and uses it.
    G2  G1 + signed commits: ``git verify-commit`` against an allowed-signers list.
    G3  G2 + pinned head: the auditor also requires the new head to descend from
        the last head it verified (trust on first use, as with ledger clients).
    G4  G3 + platform-enforced review on a self-hosted Gitea server: the branch
        accepts changes only through pull requests with two approvals, force pushes
        are disabled, and the auditor also checks through the platform API that the
        head was merged through a pull request with two approvals by non-authors.
        Needs a running Gitea (experiments/tampering/gitea_up.sh) and --with-gitea.
    G5  G3 + approver-signed approval tags: every approver signs an annotated Git
        tag on the approved commit with an SSH key; the auditor verifies the tags
        against an approver registry it holds outside the repository and requires,
        for every commit since the pinned head, two distinct registered approvers
        other than the commit's signer, including the compliance role.
    L1  tdgov ledger without trusted state and without approval signatures (ablation).
    L2  tdgov ledger with approval signatures, without trusted state (ablation).
    L3  tdgov: trusted ledger state + signed approvals + baseline chain + state binding.

Attacks (each starts from a fresh world with approved baselines v1 and v2 and
an IaC state recorded after deploying v2)
    A0  control: a legitimate change approved through the process (no attack).
    A1  history rewrite by a platform/storage administrator: the approved v2
        content is replaced and all history and hashes are recomputed.
    A2  rollback: the record is truncated to before v2 (branch reset / ledger truncation).
    A3  state tampering: the IaC state file is edited to match a drifted deployment.
    A4  unapproved baseline published by a writer who bypasses review
        (admin push / forged pointer with fabricated approval records).
    A5  replay: a previously approved baseline (v1) is re-published as current.
    A6  single insider holding valid signing credentials publishes a change
        without the second approval required by policy.
    A7  platform administrator supplies the missing second approval: an insider's
        change has one genuine approval, and the administrator adds a second one
        in another approver's name (admin impersonation on the hosting platform;
        a forged approval record in the ledger).

Usage:
    python -m experiments.tampering.run_tampering --reps 10 --out results/tampering.csv
    python -m experiments.tampering.run_tampering --overhead --out results/integrity_overhead.csv
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import ClassVar

from tdgov import canonical
from tdgov.config import ApprovalPolicy, Approver, Config, LedgerConfig, NotifyConfig
from tdgov.governance import Governance
from tdgov.integrity import check_integrity, generate_keypair, state_digest
from tdgov.ledger import FileLedger

ROOT = Path(__file__).resolve().parents[2]
ATTACKS = ["A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
VERIFIERS = ["G1", "G2", "G3", "G5", "L1", "L2", "L3"]
GITEA_VERIFIERS = ["G4"]
STATE_V2 = {"version": 4, "serial": 7, "resources": [{"type": "proxmox_virtual_environment_vm", "name": "db",
                                                      "attributes": {"network_device": [{"bridge": "vmbr1"}]}}]}


def sh(*args, cwd=None, check=True, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), cwd=cwd, check=check, capture_output=True, text=True, env=env)


# ======================================================================= Git


class GitWorld:
    """A bare 'server' repository, an engineer clone and an auditor clone."""

    def __init__(self, base: Path):
        self.base = base
        self.server = base / "server.git"
        self.dev = base / "dev"
        self.aud = base / "auditor"
        self.keys = {}
        sh("git", "init", "-q", "--bare", "-b", "main", str(self.server))
        allowed = []
        for who in ("dave", "alice"):
            k = base / f"{who}_ed25519"
            sh("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", who, "-f", str(k))
            self.keys[who] = k
            allowed.append(f"{who}@example.org {(k.with_suffix('.pub')).read_text().strip()}")
        self.allowed = base / "allowed_signers"
        self.allowed.write_text("\n".join(allowed) + "\n")
        sh("git", "clone", "-q", str(self.server), str(self.dev))
        self._cfg(self.dev, "dave")
        self.commit("v1", "blueprint v1\n", signer="dave")
        self.commit("v2", "blueprint v2\n", signer="dave")
        self.push()
        sh("git", "clone", "-q", str(self.server), str(self.aud))
        self._cfg(self.aud, "auditor")
        self.pinned = self.head(self.aud)

    def _cfg(self, repo, who):
        for k, v in (("user.name", who), ("user.email", f"{who}@example.org"), ("gpg.format", "ssh"),
                     ("gpg.ssh.allowedSignersFile", str(self.allowed)), ("commit.gpgsign", "false")):
            sh("git", "config", k, v, cwd=repo)

    def commit(self, msg, content, signer=None, repo=None, amend=False):
        repo = repo or self.dev
        (repo / "main.tf").write_text(content)
        sh("git", "add", "-A", cwd=repo)
        args = ["git", "commit", "-q", "-m", msg] + (["--amend"] if amend else [])
        if signer:
            args += [f"--gpg-sign={self.keys[signer]}"]
        sh(*args, cwd=repo)

    def push(self, force=False, repo=None):
        sh("git", "push", "-q", *(["--force"] if force else []), "origin", "HEAD:main", cwd=repo or self.dev)

    @staticmethod
    def head(repo, ref="HEAD") -> str:
        return sh("git", "rev-parse", ref, cwd=repo).stdout.strip()

    # ------------------------------------------------------------- verifiers
    def verify(self, level: str) -> tuple[bool, str]:
        sh("git", "fetch", "-q", "--force", "origin", "+main:refs/remotes/origin/main", cwd=self.aud)
        new = self.head(self.aud, "origin/main")
        if level in ("G2", "G3") and sh("git", "verify-commit", new, cwd=self.aud, check=False).returncode != 0:
            return True, "head commit not signed by an allowed signer"
        if level == "G3" and sh("git", "merge-base", "--is-ancestor", self.pinned, new,
                                cwd=self.aud, check=False).returncode != 0:
            return True, "new head does not descend from the pinned head"
        return False, ""

    # --------------------------------------------------------------- attacks
    def attack(self, a: str) -> None:
        if a == "A0":
            self.commit("v3 approved change", "blueprint v3\n", signer="dave")
            self.push()
        elif a == "A1":  # admin rewrites v2 (no access to engineers' keys) and force-pushes
            admin = self.base / "admin"
            sh("git", "clone", "-q", str(self.server), str(admin))
            self._cfg(admin, "admin")
            self.commit("v2", "blueprint v2 + open port\n", repo=admin, amend=True)
            self.push(force=True, repo=admin)
        elif a in ("A2", "A5"):  # reset main to v1 (rollback == replay of a signed older baseline)
            sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=self.dev)
            self.push(force=True)
        elif a == "A3":  # state lives in the Terraform backend, outside Git
            pass
        elif a == "A4":  # admin bypasses branch protection with an unsigned fast-forward commit
            admin = self.base / "admin"
            sh("git", "clone", "-q", str(self.server), str(admin))
            self._cfg(admin, "admin")
            self.commit("hotfix", "blueprint v2 + public db\n", repo=admin)
            self.push(repo=admin)
        elif a in ("A6", "A7"):  # insider with a valid signing key pushes without second approval
            self.commit("quick change", "blueprint v2 + bigger vm\n", signer="dave")
            self.push()


class GitTagWorld(GitWorld):
    """G5: G3 plus approvals recorded as approver-signed tags, verified by the auditor.

    The approver registry (``approvers_allowed``) and the approval policy belong to
    the auditor's configuration, not to the repository, as in L3 (assumption AS4).
    """

    APPROVERS: ClassVar[dict] = {"alice": "compliance", "bob": "infrastructure"}
    QUORUM, REQUIRED_ROLE = 2, "compliance"

    def __init__(self, base: Path):
        self.appr_keys, reg = {}, []
        base.mkdir(parents=True, exist_ok=True)
        for who in self.APPROVERS:
            k = base / f"approver_{who}_ed25519"
            sh("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", who, "-f", str(k))
            self.appr_keys[who] = k
            reg.append(f"{who}@example.org {(k.with_suffix('.pub')).read_text().strip()}")
        self.registry = base / "approvers_allowed"
        self.registry.write_text("\n".join(reg) + "\n")
        super().__init__(base)  # v1 and v2 committed and pushed
        for sha in sh("git", "rev-list", "HEAD", cwd=self.dev).stdout.split():
            self.approve(sha, "alice")
            self.approve(sha, "bob")
        self.push_tags()
        sh("git", "fetch", "-q", "--force", "origin", "+refs/tags/*:refs/tags/*", cwd=self.aud)

    def approve(self, sha: str, who: str, repo: Path | None = None, key: Path | None = None) -> None:
        """Create an annotated tag on ``sha`` signed with ``key`` (default: the approver's own key)."""
        repo = repo or self.dev
        sh("git", "-c", f"user.name={who}", "-c", f"user.email={who}@example.org", "-c", "gpg.format=ssh",
           "-c", f"user.signingkey={key or self.appr_keys[who]}", "tag", "-s", "-f",
           "-m", f"approve {sha} by {who}", f"approve/{sha[:12]}/{who}", sha, cwd=repo)

    def push_tags(self, repo: Path | None = None) -> None:
        sh("git", "push", "-q", "--force", "origin", "refs/tags/*:refs/tags/*", cwd=repo or self.dev)

    def _signer(self, obj: str, kind: str) -> str | None:
        """Principal of a good SSH signature on a commit or tag, checked against the given registry."""
        reg = self.registry if kind == "tag" else self.allowed
        r = sh("git", "-c", f"gpg.ssh.allowedSignersFile={reg}", "verify-" + kind, "--raw", obj,
               cwd=self.aud, check=False)
        out = r.stdout + r.stderr
        if r.returncode != 0 or 'Good "git" signature for ' not in out:
            return None
        return out.split('Good "git" signature for ', 1)[1].split()[0].split("@")[0]

    def verify(self, level: str = "G5") -> tuple[bool, str]:
        detected, why = super().verify("G3")
        if detected:
            return detected, why
        sh("git", "fetch", "-q", "--force", "--prune", "--prune-tags", "origin", "+refs/tags/*:refs/tags/*",
           cwd=self.aud)
        new = self.head(self.aud, "origin/main")
        tags = sh("git", "tag", "-l", "approve/*", cwd=self.aud).stdout.split()
        for sha in sh("git", "rev-list", f"{self.pinned}..{new}", cwd=self.aud).stdout.split():
            author = self._signer(sha, "commit")
            ok = set()
            for t in tags:
                if sh("git", "rev-parse", f"{t}^{{commit}}", cwd=self.aud).stdout.strip() != sha:
                    continue
                who = self._signer(t, "tag")
                if who in self.APPROVERS and who != author:
                    ok.add(who)
            if len(ok) < self.QUORUM or not any(self.APPROVERS[w] == self.REQUIRED_ROLE for w in ok):
                return True, f"commit {sha[:12]} has {len(ok)} valid approver signature(s)"
        return False, ""

    def attack(self, a: str):
        if a == "A0":
            self.commit("v3 approved change", "blueprint v3\n", signer="dave")
            sha = self.head(self.dev)
            self.approve(sha, "alice")
            self.approve(sha, "bob")
            self.push()
            self.push_tags()
        elif a == "A6":  # insider with a valid commit key; only one approver signs
            self.commit("quick change", "blueprint v2 + bigger vm\n", signer="dave")
            self.approve(self.head(self.dev), "alice")
            self.push()
            self.push_tags()
        elif a == "A7":  # one genuine approval; the administrator adds a tag in bob's name with its own key
            self.commit("quick change", "blueprint v2 + bigger vm\n", signer="dave")
            sha = self.head(self.dev)
            self.approve(sha, "alice")
            self.push()
            self.push_tags()
            admin = self.base / "admin"
            sh("git", "clone", "-q", str(self.server), str(admin))
            sh("git", "fetch", "-q", "origin", "+refs/tags/*:refs/tags/*", cwd=admin)
            akey = self.base / "admin_ed25519"
            sh("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "admin", "-f", str(akey))
            self.approve(sha, "bob", repo=admin, key=akey)
            self.push_tags(repo=admin)
        else:
            return super().attack(a)
        return None


class Gitea:
    """Minimal client for a local Gitea used as a code-hosting platform with enforced review."""

    def __init__(self, url: str, admin_user: str, admin_token: str):
        import requests

        self.url, self.admin_user, self.admin_token = url.rstrip("/"), admin_user, admin_token
        self.s = requests.Session()
        self.tokens: dict[str, str] = {}
        self.passwords: dict[str, str] = {}
        self._setup()

    def api(self, method, path, who=None, sudo=None, ok=(200, 201, 204), **kw):
        tok = self.admin_token if who in (None, "admin") else self.tokens[who]
        headers = {"Authorization": f"token {tok}"}
        if sudo:
            headers["Sudo"] = sudo
        r = self.s.request(method, self.url + "/api/v1" + path, headers=headers, timeout=30, **kw)
        if ok and r.status_code not in ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:200]}")
        return r

    def _setup(self):
        import secrets

        for u in ("dave", "alice", "bob", "auditor"):
            pw = secrets.token_hex(12)
            self.passwords[u] = pw
            r = self.api("GET", f"/users/{u}", ok=None)
            if r.status_code == 404:
                self.api("POST", "/admin/users", json={"username": u, "email": f"{u}@example.org", "password": pw,
                                                       "must_change_password": False})
            else:
                self.api("PATCH", f"/admin/users/{u}", json={"login_name": u, "source_id": 0, "password": pw,
                                                             "must_change_password": False})
            name = "tdgov-" + secrets.token_hex(4)
            r = self.s.post(f"{self.url}/api/v1/users/{u}/tokens", auth=(u, pw), timeout=30,
                            json={"name": name, "scopes": ["write:repository", "write:issue",
                                                          "read:organization", "read:user"]})
            r.raise_for_status()
            self.tokens[u] = r.json()["sha1"]
        if self.api("GET", "/orgs/infra", ok=None).status_code == 404:
            self.api("POST", "/orgs", json={"username": "infra", "visibility": "private"})

    def clone_url(self, repo, who):
        user, tok = (self.admin_user, self.admin_token) if who == "admin" else (who, self.tokens[who])
        host = self.url.split("://", 1)[1]
        return f"{self.url.split('://')[0]}://{user}:{tok}@{host}/infra/{repo}.git"


class GiteaWorld(GitWorld):
    """G4: Git hosted on Gitea with branch protection that enforces two approvals."""

    PROTECTION: ClassVar[dict] = {"rule_name": "main", "enable_push": False, "enable_force_push": False,
                  "required_approvals": 2, "block_on_rejected_reviews": True, "dismiss_stale_approvals": True}

    def __init__(self, base: Path, gitea: Gitea):
        import uuid

        self.base, self.g = base, gitea
        self.repo = "bp-" + uuid.uuid4().hex[:10]
        self.g.api("POST", "/orgs/infra/repos", json={"name": self.repo, "default_branch": "main", "private": True})
        self.g.api("PATCH", f"/repos/infra/{self.repo}",
                   json={"allow_fast_forward_only_merge": True, "default_merge_style": "fast-forward-only"})
        for u, perm in (("dave", "write"), ("alice", "write"), ("bob", "write"), ("auditor", "read")):
            self.g.api("PUT", f"/repos/infra/{self.repo}/collaborators/{u}", json={"permission": perm})
        self.keys, allowed = {}, []
        for who in ("dave", "alice"):
            k = base / f"{who}_ed25519"
            sh("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", who, "-f", str(k))
            self.keys[who] = k
            allowed.append(f"{who}@example.org {(k.with_suffix('.pub')).read_text().strip()}")
        self.allowed = base / "allowed_signers"
        self.allowed.write_text("\n".join(allowed) + "\n")
        self.dev, self.aud = base / "dev", base / "auditor"
        self.dev.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.dev)
        sh("git", "remote", "add", "origin", self.g.clone_url(self.repo, "dave"), cwd=self.dev)
        self._cfg(self.dev, "dave")
        self.commit("v1", "blueprint v1\n", signer="dave")
        self.push()                                       # initial import before protection
        self.protect()
        self.change_via_pr("v2", "blueprint v2\n", approvers=("alice", "bob"))
        sh("git", "clone", "-q", self.g.clone_url(self.repo, "auditor"), str(self.aud))
        self._cfg(self.aud, "auditor")
        self.pinned = self.head(self.aud)

    def protect(self):
        self.g.api("POST", f"/repos/infra/{self.repo}/branch_protections", json=self.PROTECTION)

    def unprotect(self):
        self.g.api("DELETE", f"/repos/infra/{self.repo}/branch_protections/main")

    def try_push(self, repo=None, force=False) -> bool:
        r = sh("git", "push", "-q", *(["--force"] if force else []), "origin", "HEAD:main",
               cwd=repo or self.dev, check=False)
        return r.returncode == 0

    def open_pr(self, branch, msg, content):
        sh("git", "fetch", "-q", "origin", "main", cwd=self.dev)
        sh("git", "checkout", "-q", "-B", branch, "origin/main", cwd=self.dev)
        self.commit(msg, content, signer="dave")
        sh("git", "push", "-q", "--force", "origin", f"{branch}:{branch}", cwd=self.dev)
        sh("git", "checkout", "-q", "main", cwd=self.dev)
        for _ in range(100):  # Gitea indexes pushed branches asynchronously
            if self.g.api("GET", f"/repos/infra/{self.repo}/branches/{branch}", who="dave", ok=None).status_code == 200:
                break
            time.sleep(0.1)
        pr = self.g.api("POST", f"/repos/infra/{self.repo}/pulls", who="dave",
                        json={"head": branch, "base": "main", "title": msg}).json()
        return pr["number"]

    def approve(self, n, who, sudo=False):
        if sudo:  # the site administrator acts in another user's name
            self.g.api("POST", f"/repos/infra/{self.repo}/pulls/{n}/reviews", sudo=who,
                       json={"event": "APPROVED", "body": "lgtm"})
        else:
            self.g.api("POST", f"/repos/infra/{self.repo}/pulls/{n}/reviews", who=who,
                       json={"event": "APPROVED", "body": "lgtm"})

    def merge(self, n) -> bool:
        for _ in range(60):  # wait while Gitea is still computing mergeability asynchronously
            pr = self.g.api("GET", f"/repos/infra/{self.repo}/pulls/{n}", who="dave").json()
            if pr.get("mergeable") or pr.get("state") != "open":
                break
            time.sleep(0.25)
        for _ in range(20):
            r = self.g.api("POST", f"/repos/infra/{self.repo}/pulls/{n}/merge", who="dave", ok=None,
                           json={"Do": "fast-forward-only"})
            if r.status_code in (200, 204):
                return True
            if "approv" in r.text.lower() or "review" in r.text.lower():
                return False  # refused by the review policy
            time.sleep(0.25)
        self.last_merge_error = f"{r.status_code} {r.text[:200]}"
        return False

    def change_via_pr(self, msg, content, approvers=("alice", "bob")):
        n = self.open_pr("change-" + msg.replace(" ", "-"), msg, content)
        for who in approvers:
            self.approve(n, who)
        assert self.merge(n), f"legitimate merge failed: {getattr(self, 'last_merge_error', '')}"
        sh("git", "fetch", "-q", "origin", "main", cwd=self.dev)
        sh("git", "reset", "-q", "--hard", "origin/main", cwd=self.dev)

    # ------------------------------------------------------------- verifier
    def verify(self, level: str = "G4") -> tuple[bool, str]:
        detected, why = super().verify("G3")
        if detected:
            return detected, why
        sha = self.head(self.aud, "origin/main")
        prs = self.g.api("GET", f"/repos/infra/{self.repo}/pulls", who="auditor",
                         params={"state": "closed", "limit": 50}).json()
        pr = next((p for p in prs if p.get("merged") and sha in (p.get("merge_commit_sha"), p["head"]["sha"])), None)
        if pr is None:
            return True, "head not merged through a pull request"
        reviews = self.g.api("GET", f"/repos/infra/{self.repo}/pulls/{pr['number']}/reviews", who="auditor").json()
        ok = {r["user"]["login"] for r in reviews
              if r["state"] == "APPROVED" and not r.get("dismissed") and r["user"]["login"] != pr["user"]["login"]}
        if len(ok) < 2:
            return True, f"pull request has {len(ok)} qualifying approval(s)"
        return False, ""

    # -------------------------------------------------------------- attacks
    def attack(self, a: str):
        if a == "A0":
            self.change_via_pr("v3 approved change", "blueprint v3\n")
        elif a == "A1":  # administrator lifts protection, rewrites v2 unsigned, force-pushes, restores
            self.unprotect()
            admin = self.base / "admin"
            sh("git", "clone", "-q", self.g.clone_url(self.repo, "admin"), str(admin))
            self._cfg(admin, "admin")
            self.commit("v2", "blueprint v2 + open port\n", repo=admin, amend=True)
            assert self.try_push(repo=admin, force=True)
            self.protect()
        elif a in ("A2", "A5"):  # administrator rolls main back to the signed, reviewed v1
            self.unprotect()
            admin = self.base / "admin"
            sh("git", "clone", "-q", self.g.clone_url(self.repo, "admin"), str(admin))
            sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=admin)
            assert self.try_push(repo=admin, force=True)
            self.protect()
        elif a == "A3":
            pass
        elif a == "A4":  # writer pushes an unreviewed change directly
            self.commit("hotfix", "blueprint v2 + public db\n")
            if not self.try_push():
                return "prevented: direct push rejected by branch protection"
        elif a == "A6":  # insider with a valid key: direct push, then a PR with only one approval
            self.commit("quick change", "blueprint v2 + bigger vm\n", signer="dave")
            pushed = self.try_push()
            sh("git", "reset", "-q", "--hard", "HEAD~1", cwd=self.dev)
            n = self.open_pr("quick-change", "quick change", "blueprint v2 + bigger vm\n")
            self.approve(n, "alice")
            if not pushed and not self.merge(n):
                return "prevented: push rejected and merge blocked (1 of 2 approvals)"
        elif a == "A7":  # one genuine approval; the administrator approves in bob's name
            n = self.open_pr("quick-change", "quick change", "blueprint v2 + bigger vm\n")
            self.approve(n, "alice")
            self.approve(n, "bob", sudo=True)
            assert self.merge(n)
        return None


# ==================================================================== ledger


class LedgerWorld:
    def __init__(self, base: Path, signatures: bool, trusted: bool):
        self.base = base
        bp = base / "blueprint"
        shutil.copytree(ROOT / "blueprint", bp)
        self.bp = bp
        self.cfg = Config(
            blueprint_name="exp", blueprint_dir=str(bp), base_dir=str(base),
            ledger=LedgerConfig(backend="file", file_path=str(base / "ledger.jsonl")),
            approval=ApprovalPolicy(quorum=2, required_roles=["compliance"], require_signatures=signatures),
            approvers=[Approver("alice", "compliance"), Approver("bob", "infrastructure"),
                       Approver("dave", "software-architecture")],
            notify=NotifyConfig(channels=[]), scan_unmanaged=False, tfvars_file=None,
        )
        self.keys = {}
        if signatures:
            for a in self.cfg.approvers:
                p = base / f"{a.id}.key"
                a.public_key = generate_keypair(p)
                self.keys[a.id] = p.read_text().strip()
        self.path = base / "ledger.jsonl"
        self.ledger = FileLedger(self.path, base / "trusted.json" if trusted else None)
        self.gov = Governance(self.ledger, self.cfg)
        self.state_file = base / "terraform.tfstate"
        self.approve_change("v1", author="carol")
        self.approve_change("v2", author="carol")
        self.state_file.write_text(json.dumps(STATE_V2))
        self.gov.record_state(state_digest(self.state_file.read_text()), 2, "pipeline")
        self.ledger.verify()  # the auditor's last verified state

    def _edit(self, text):
        (self.bp / "variables.tf").write_text((self.bp / "variables.tf").read_text() + f"\n# {text}\n")

    def approve_change(self, label, author="carol", approvers=("alice", "bob")):
        self._edit(label)
        cr = self.gov.submit(canonical.bundle(self.bp), author=author, message=label)
        for who in approvers:
            self.gov.approve(cr["cr_id"], who, signing_key=self.keys.get(who))
        return cr

    def _forge_approval(self, cr, who, role):
        self.ledger.put_json(self.gov._k("approval", cr["cr_id"], who),
                             {"cr_id": cr["cr_id"], "approver": who, "role": role, "decision": "approve",
                              "digest": cr["digest"], "base_digest": cr["base_digest"], "comment": "", "at": "",
                              **({"signature": "AAAA"} if self.keys else {})})

    def _forge_pointer(self, cr, approvers):
        prev = self.gov.approved_baseline()
        self.ledger.put_json(self.gov._k("approved"), {
            "version": prev["version"] + 1, "digest": cr["digest"], "cr_id": cr["cr_id"], "author": cr["author"],
            "approvers": list(approvers), "approved_at": "", "previous_digest": prev["digest"]})

    def _rewrite_file(self, entries):
        prev = FileLedger.GENESIS
        for i, e in enumerate(entries, start=1):
            e["seq"], e["prev"] = i, prev
            e["hash"] = FileLedger._entry_hash(e)
            prev = e["hash"]
        self.path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in entries))

    # --------------------------------------------------------------- attacks
    def attack(self, a: str) -> None:
        import base64

        g = self.gov
        if a == "A0":
            self.approve_change("v3")
        elif a == "A1":
            # Replace the content of approved v2 everywhere and recompute every hash.
            v2 = g.approved_baseline()
            self._edit("v2 + open port")
            nb = canonical.bundle(self.bp)
            entries = [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]
            for e in entries:
                if e["key"].endswith(f"blob:{v2['digest']}"):
                    e["key"], e["value"] = e["key"].replace(v2["digest"], nb.digest), base64.b64encode(nb.data).decode()
                elif e["key"].endswith(f"manifest:{v2['digest']}"):
                    e["key"] = e["key"].replace(v2["digest"], nb.digest)
                    e["value"] = base64.b64encode(json.dumps(nb.manifest, sort_keys=True).encode()).decode()
                else:
                    val = base64.b64decode(e["value"])
                    if v2["digest"].encode() in val:
                        e["value"] = base64.b64encode(val.replace(v2["digest"].encode(), nb.digest.encode())).decode()
                e["key"] = e["key"].replace(v2["digest"], nb.digest)
            self._rewrite_file(entries)
        elif a == "A2":
            v2 = g.approved_baseline()
            entries = [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]
            cut = next(i for i, e in enumerate(entries) if e["key"].endswith("approved")
                       and json.loads(base64.b64decode(e["value"]))["digest"] == v2["digest"])
            self.path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in entries[:cut]))
        elif a == "A3":
            st = copy.deepcopy(STATE_V2)
            st["resources"][0]["attributes"]["network_device"][0]["bridge"] = "vmbr0"
            self.state_file.write_text(json.dumps(st))
        elif a == "A4":
            self._edit("v2 + public db")
            cr = g.submit(canonical.bundle(self.bp), author="mallory", message="hotfix")
            self._forge_approval(cr, "alice", "compliance")
            self._forge_approval(cr, "bob", "infrastructure")
            self._forge_pointer(cr, ["alice", "bob"])
        elif a == "A5":
            history = g.baseline_history()
            v1, cur = history[0], history[-1]
            g.ledger.put_json(g._k("approved"), {**v1, "version": cur["version"] + 1, "previous_digest": cur["digest"]})
        elif a == "A6":
            # alice (valid key) approves her own colleague's CR alone, then writes the pointer.
            self._edit("v2 + bigger vm")
            cr = g.submit(canonical.bundle(self.bp), author="carol", message="quick change")
            g.approve(cr["cr_id"], "alice", signing_key=self.keys.get("alice"))
            if not self.keys:  # without signatures, fabricate the second approval
                self._forge_approval(cr, "bob", "infrastructure")
            self._forge_pointer(cr, ["alice", "bob"])
        elif a == "A7":
            # one genuine approval; the ledger administrator adds bob's approval record
            self._edit("v2 + bigger vm")
            cr = g.submit(canonical.bundle(self.bp), author="carol", message="quick change")
            g.approve(cr["cr_id"], "alice", signing_key=self.keys.get("alice"))
            self._forge_approval(cr, "bob", "infrastructure")
            self._forge_pointer(cr, ["alice", "bob"])

    def verify(self) -> tuple[bool, str]:
        found = check_integrity(self.gov, self.state_file.read_text())
        return (bool(found), "; ".join(sorted({f.check for f in found})))


# ================================================================ experiment


def run_one(attack: str, verifier: str, gitea: Gitea | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="tdgov-tamper-") as tmp:
        base = Path(tmp)
        if verifier == "G4":
            world = GiteaWorld(base, gitea)
        elif verifier == "G5":
            world = GitTagWorld(base)
        elif verifier.startswith("G"):
            world = GitWorld(base)
        else:
            world = LedgerWorld(base, signatures=verifier in ("L2", "L3"), trusted=verifier == "L3")
        prevented = world.attack(attack)
        t0 = time.perf_counter()
        detected, why = world.verify(verifier) if verifier.startswith("G") else world.verify()
        dt = time.perf_counter() - t0
    if prevented:  # the platform refused the manipulation; nothing reached the auditor
        detected, why = True, prevented
    expected = attack != "A0"
    outcome = ("prevented" if prevented else "true-positive" if detected else "false-negative") if expected else \
              ("false-positive" if detected else "true-negative")
    return {"attack": attack, "verifier": verifier, "detected": detected, "prevented": bool(prevented),
            "outcome": outcome, "evidence": why, "verify_ms": round(dt * 1000, 2)}


def overhead(sizes: list[int], reps: int) -> list[dict]:
    """Integrity-check time versus number of approved baseline versions."""
    rows = []
    for n in sizes:
        for rep in range(1, reps + 1):
            with tempfile.TemporaryDirectory(prefix="tdgov-ovh-") as tmp:
                w = LedgerWorld(Path(tmp), signatures=True, trusted=True)
                for i in range(n - 2):
                    w.approve_change(f"v{i + 3}")
                t0 = time.perf_counter()
                assert check_integrity(w.gov, w.state_file.read_text()) == []
                dt = time.perf_counter() - t0
                rows.append({"baselines": n, "rep": rep, "ledger_entries": w.ledger.stats()["entries"],
                             "ledger_kib": round(w.ledger.stats()["bytes_on_disk"] / 1024, 1),
                             "integrity_ms": round(dt * 1000, 1)})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--overhead", action="store_true", help="measure integrity-check cost instead")
    ap.add_argument("--sizes", type=int, nargs="*", default=[10, 50, 100, 200])
    ap.add_argument("--out", default="results/tampering.csv")
    ap.add_argument("--verifiers", nargs="*", help="run only these verifiers (default: all available)")
    ap.add_argument("--with-gitea", action="store_true",
                    help="add G4 (needs TDGOV_GITEA_URL, TDGOV_GITEA_ADMIN, TDGOV_GITEA_TOKEN)")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.overhead:
        rows = overhead(args.sizes, args.reps)
    else:
        import os

        verifiers = VERIFIERS[:3] + (GITEA_VERIFIERS if args.with_gitea else []) + VERIFIERS[3:]
        if args.verifiers:
            verifiers = [v for v in verifiers if v in args.verifiers]
        gitea = Gitea(os.environ.get("TDGOV_GITEA_URL", "http://127.0.0.1:3000"),
                      os.environ.get("TDGOV_GITEA_ADMIN", "tdgov-admin"),
                      os.environ["TDGOV_GITEA_TOKEN"]) if args.with_gitea else None
        rows = []
        for rep in range(1, args.reps + 1):
            for a in ATTACKS:
                for v in verifiers:
                    r = run_one(a, v, gitea)
                    r["rep"] = rep
                    rows.append(r)
                    print(f"[rep {rep}] {a} vs {v}: {r['outcome']} {r['evidence']}", flush=True)
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(summary(rows, args.overhead))


def summary(rows, is_overhead=False) -> str:
    if is_overhead:
        out = ["| Approved baselines | Ledger entries | Ledger (KiB) | Integrity check (ms), median |", "|---|---|---|---|"]
        for n in sorted({r["baselines"] for r in rows}):
            rs = [r for r in rows if r["baselines"] == n]
            out.append(f"| {n} | {rs[0]['ledger_entries']} | {rs[0]['ledger_kib']} | "
                       f"{statistics.median(r['integrity_ms'] for r in rs):.1f} |")
        return "\n".join(out)
    vs = [v for v in ["G1", "G2", "G3", "G4", "G5", "L1", "L2", "L3"] if any(r["verifier"] == v for r in rows)]
    out = ["| Attack | " + " | ".join(vs) + " |", "|---|" + "---|" * len(vs)]
    for a in ATTACKS:
        cells = []
        for v in vs:
            rs = [r for r in rows if r["attack"] == a and r["verifier"] == v]
            det = sum(r["detected"] for r in rs)
            prev = sum(bool(r.get("prevented")) for r in rs)
            cells.append(f"{det}/{len(rs)}" + (f" (P{prev})" if prev else ""))
        out.append(f"| {a} | " + " | ".join(cells) + " |")
    return "\n".join(out)


if __name__ == "__main__":
    main()
