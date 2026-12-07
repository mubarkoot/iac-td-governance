# tdgov: compliance-by-design governance for Infrastructure as Code

Reference implementation and replication package for the article

> Mubarkoot, M., Mellaoui, W., Altmann, J., & Egger, B. *From Drift to Decision: Verifiable Governance of Infrastructure Technical Debt.* (under review)

Configuration drift is a form of infrastructure technical debt: an undocumented deviation of the deployed
infrastructure from its approved specification is expedient when made and raises the cost of every later change.
Drift detectors compare the deployed state with a recorded *desired state* and assume that this desired state is
trustworthy. tdgov treats the approved Infrastructure as Code (IaC) baseline as a governed, tamper-evident
artifact. Blueprints are validated against policy-as-code rules, stored in a verifiable ledger, changed only
through signed multi-stakeholder approval, and deployed through a unidirectional pipeline. Audits then verify
**both** questions on every run:

1. *Is the desired state the one that was approved?* This covers the ledger, the chain of approved baselines,
   approval signatures, and the IaC state digest recorded after the last approved deployment.
2. *Does the deployed infrastructure match it?* This covers refresh-only plan, plan, and the unmanaged-resource scan.

```
  stakeholders ──(1) design──► blueprint/ ──(2) validate──► policies/ (OPA/conftest)
        ▲                                                        │
        │ (5) report                                   (3) submit │ canonical bundle + digest
        │                                                        ▼
  tdgov audit ◄──(4) compare── Proxmox ◄──(7) deploy── ledger (immudb) ◄──(6) approve── approvers
```

## How the code maps to the paper

| Framework step (Fig. 1) | Design requirement (Table 3) | Implementation |
|---|---|---|
| 1. Design blueprint | DR1 single executable baseline | `blueprint/` (Terraform/HCL, pinned providers) |
| 2. Validate blueprint | DR4 automated validation | `tdgov validate`: `fmt`, `validate`, plan + `policies/main.rego` |
| 3. Store in immutable repository | DR3 tamper-evident versioned record | `tdgov/canonical.py`, `tdgov/ledger.py` (immudb with proof verification) |
| 4. Audit deployed state | DR5 detect deviations | `tdgov audit`: refresh-only plan, plan, unmanaged-VM scan |
| 5. Report mismatches | DR5 | `tdgov/notify.py` (stdout, webhook, e-mail), `tdgov report` |
| 6. Change request and approval | DR2 multi-stakeholder approval | `tdgov submit` / `approve` / `reject` (quorum, required roles, no self-approval) |
| 7. Deployment pipeline | DR4, DR6 restrict out-of-band changes | `tdgov deploy` (ledger copy only) + `deploy/proxmox-rbac.sh` |
| Break-glass procedure (Section 3) | DR6 | `tdgov breakglass open/close` |
| Secrets management rule (Section 3) | – | `tdgov/secrets.py` (env or Vault), policy TDGOV-007/008 |
| Desired-state integrity (Section 3.1, D5) | DR7 verify baseline and state before use | `tdgov/integrity.py`: ledger trusted state, baseline chain, Ed25519 approval signatures, state binding; `tdgov integrity`, `tdgov keygen` |

## Drift taxonomy (Section 3.1) and where each class is handled

| Class | Example | Mechanism | Evaluated in |
|---|---|---|---|
| D1 attribute drift | VM resized, NIC moved to public bridge, firewall off | refresh-only plan | Exp. 1 (S1–S6) |
| D2 resource deletion | VM deleted out of band | refresh-only plan / plan | Exp. 1 (S9) |
| D3 unmanaged resource | VM created in the blueprint's ID range | Proxmox API scan | Exp. 1 (S7) |
| D4 in-guest drift | PostgreSQL port changed inside the guest | not covered (documented blind spot) | Exp. 1 (S8) |
| D5 baseline tampering | history rewrite, rollback, state edit, forged approval, replay, admin-supplied approval | `tdgov/integrity.py` | Exp. 2 (A1–A7) |

Policy rules (`policies/main.rego`):

| ID | Rule |
|---|---|
| TDGOV-001 | VM disks and cloud-init drives on approved encrypted datastores |
| TDGOV-002 | Database attached to the private bridge only |
| TDGOV-003 | No default PostgreSQL port |
| TDGOV-004 | Only supported PostgreSQL major versions (prevents version debt) |
| TDGOV-005 | Ownership and role tags on every VM |
| TDGOV-006 | Firewall enabled on every NIC |
| TDGOV-007 | Secret variables marked sensitive and never defaulted |
| TDGOV-008 | No hard-coded secret literals |
| TDGOV-009 | Provider versions pinned |

## Repository layout

```
blueprint/        Reference topology from the paper: DNS -> load balancer -> 2 app servers -> DB (private subnet)
policies/         Rego rules, site data and unit tests
tdgov/            Governance toolkit (CLI: tdgov)
experiments/      Drift-injection experiment and scalability benchmark, plus analysis
deploy/           cron, systemd timer, Proxmox RBAC setup
config/           Example configuration
tests/            Unit tests (no cloud access required)
docs/             Architecture, trust model and detection scope
```

## Quick start

Requirements: Python 3.10+, Terraform 1.6+ (or OpenTofu), conftest, a Proxmox VE 8/9 cluster, and immudb
(`docker compose up -d immudb`).

```bash
pip install -e ".[immudb]"
cp config/tdgov.example.yaml tdgov.yaml               # adjust approvers, ledger, notifications
cp blueprint/terraform.tfvars.example blueprint/terraform.tfvars

export PROXMOX_VE_ENDPOINT=https://pve01:8006/ PROXMOX_VE_API_TOKEN='tdgov-pipeline@pve!deploy=...'
export IMMUDB_USER=tdgov IMMUDB_PASSWORD=...
export TDGOV_DB_ADMIN_PASSWORD=...                     # or configure the Vault provider
export DNS_UPDATE_SERVER=... DNS_UPDATE_KEYNAME=... DNS_UPDATE_KEYALGORITHM=hmac-sha256 DNS_UPDATE_KEYSECRET=...

tdgov validate                                        # Step 2
tdgov submit -m "initial baseline" --author dave      # Steps 3, 6
tdgov approve cr-... --approver alice                 # Step 6 (compliance)
tdgov approve cr-... --approver bob                   # Step 6 (infrastructure) -> baseline v1
tdgov deploy                                          # Step 7
tdgov audit                                           # Steps 4-5 (exit 2 if deviations found)
```

Schedule audits with `deploy/cron/tdgov.cron` or the systemd timer in `deploy/systemd/`. Detection latency is
bounded by the audit interval.

For evaluation without immudb, set `ledger.backend: file`. This uses a SHA-256 hash-chained ledger whose
`tdgov ledger verify` detects modified, deleted or reordered entries.

## Experiments

See [`experiments/README.md`](experiments/README.md).

* **Drift injection** (reported in the paper): ten scenarios (memory, CPU, tags, database moved to a public bridge,
  firewall disabled, extra disk, unmanaged VM, guest-level change, VM deleted, control) injected out of band through
  the Proxmox API at random times relative to the audit schedule, for tdgov and a refresh-only baseline. Reports
  detection rate, detection latency, false-positive rate, audit overhead and recovery. The run reported in the paper
  (nested Proxmox VE 9.3.1 lab, see [`deploy/lab/`](deploy/lab/README.md)) is in `results/lab/`; replications at 60 s and 300 s audit intervals are in `results/lab/intervals/`.
* **Scalability**: audit overhead versus blueprint size (10 to 400 resources) without a cloud provider.
* **Tampering experiment** (reported in the paper, Table 4): seven attacks on the desired state (A1–A7) plus a control, against Git with
  protected branches, signed commits, and a pinned head (G1–G3), Git on a self-hosted Gitea server with platform-enforced
  review (G4), Git with approver-signed approval tags verified against an external approver registry (G5), and three
  ledger configurations (two ablations), 640 trials. G1–G3, G5 and L1–L3 run locally with no cloud
  provider; G4 needs a local Gitea (see [`docs/REPRODUCE.md`](docs/REPRODUCE.md)). Results of the run reported in the
  paper are in `results/paper/`.

## Detection scope and limitations

* Drift detection follows Terraform's state model. Changes inside guest operating systems are not visible
  (scenario S8 documents this blind spot). Attributes that the provider does not read back are invisible too:
  bpg/proxmox ignores disks that the configuration does not declare, so an extra disk attached out of band
  (scenario S6) is not detected by tdgov or by a refresh-only plan. Resources created outside Terraform are covered by the
  unmanaged-VM scan only within the blueprint's tag or VM ID range.
* Prevention depends on access control. With `deploy/proxmox-rbac.sh` applied, only the pipeline identity
  can modify governed resources. Without it, the framework detects out-of-band changes but cannot prevent them.
* Approvals can be signed (`approval.require_signatures: true`, keys from `tdgov keygen`). Without signatures,
  an actor with ledger write access could record approvals on behalf of others. Experiment 2 quantifies this
  with ablation L1.
* The trusted ledger state is kept by the auditor. Run the auditor under an identity separate from ledger
  administrators, and back up its state directory. Otherwise a full rewrite of the ledger is not detectable.
* Secrets are injected at deployment time, but the rendered cloud-init snippet for the database is stored on the
  Proxmox snippets datastore and the value is recorded in Terraform state. Restrict access to both and encrypt
  the state backend.

## Tests

```bash
pip install -e ".[dev]"
pytest -q            # Python unit tests
opa test policies    # policy unit tests
```

## Citation

See `CITATION.cff`. Licensed under the MIT License.
