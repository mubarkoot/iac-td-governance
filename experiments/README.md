# Experiments

## 1. Drift injection (detection effectiveness and latency)

Addresses the evaluation gap noted in Section 6.3 of the paper: it measures, rather than asks experts about,
whether and how quickly out-of-band changes are detected.

**Prerequisites:** a dedicated lab Proxmox node (a single nested node is enough; see `deploy/lab/README.md`); the reference blueprint approved and deployed (`tdgov deploy`);
a Proxmox token that can modify the blueprint's VMs (the injector deliberately bypasses the pipeline);
`scan_unmanaged: true` with `unmanaged_vmid_range` covering VM ID 9150.

```bash
python -m experiments.drift_injection.run_experiment \
    --config tdgov.yaml --node pve01 --reps 5 --interval 120 --max-audits 3 \
    --out results/drift_injection.csv
python -m experiments.analyze results/drift_injection.csv
```

**Procedure for each trial** (scenarios run in randomized order in every repetition):

1. pre-audit: the trial is skipped unless the environment is compliant;
2. wait a uniformly random offset within the audit interval, then inject the change (see `scenarios.yaml`);
3. run audits on the interval schedule until the change is detected or `--max-audits` audits have passed;
4. revert the change and run a post-audit to confirm recovery.

**Metrics:** detection rate for detectable scenarios, false-positive rate (control and blind-spot scenarios),
detection latency (mean, median, p95), audit duration, child CPU time and peak memory of Terraform, ledger growth,
and recovery rate.

Scenario S8 (a change inside the guest) is *expected not to be detected*. It is included to measure and report
the documented blind spot honestly, not to inflate the detection rate.

## 2. Scalability (audit overhead versus blueprint size)

```bash
python -m experiments.scalability.run_scalability --sizes 10 50 100 200 400 --reps 3
python -m experiments.analyze --scalability results/scalability.csv
```

This uses Terraform's built-in `terraform_data` resource, so no cloud provider is needed. It isolates the
framework's own cost (canonical bundling, ledger write, refresh-only plan, plan) from provider API latency.
Pass `--terraform tofu` to benchmark OpenTofu.

Example run (OpenTofu 1.9.0, file ledger, 2 vCPU container; illustrative, not a result for the paper):

| Resources | Refresh-only plan (s) | Full plan (s) | Total audit (s) | Bundle (KiB) |
|---|---|---|---|---|
| 10 | 0.05 | 0.05 | 0.10 | 0.4 |
| 50 | 0.10 | 0.12 | 0.21 | 0.6 |
| 100 | 0.13 | 0.17 | 0.30 | 0.9 |
| 200 | 0.24 | 0.31 | 0.55 | 1.5 |

## 3. Tampering with the desired state (Experiment 2, RQ3)

```bash
python -m experiments.tampering.run_tampering --reps 10 --out results/tampering.csv
python -m experiments.tampering.run_tampering --overhead --reps 5 --sizes 10 50 100 200 --out results/integrity_overhead.csv
```

Each trial builds a fresh world with approved baselines v1 and v2 and a recorded IaC state, executes one attack,
and asks one verifier whether the desired state can be trusted. Git worlds use real repositories with SSH commit
signing (`ssh-keygen`, Git ≥ 2.34). See the module docstring for the verifiers (G1–G5, L1–L3) and attacks (A0–A7); G4 needs a local Gitea server (`docs/REPRODUCE.md`).
The outcome of each verifier is mostly fixed by its design. The experiment makes these properties executable,
reproducible and falsifiable, and the ablations L1/L2 show what each mechanism contributes.

## 1b. Baseline treatment for Experiment 1

Run the drift-injection experiment twice, once with `--treatment tdgov` and once with `--treatment refresh-only`
(a scheduled `terraform plan -refresh-only` of the Git working copy). `analyze.py` then reports detection rate
with 95% Wilson intervals per treatment and drift class.

## Reported run

`results/lab/` holds the run reported in the paper: both treatments, 10 scenarios × 5 repetitions, interval 120 s,
at most 3 audits, seed 42, on the nested lab described in `results/lab/ENVIRONMENT.md`.

| | tdgov | refresh-only |
|---|---|---|
| Detectable scenarios detected | 35/40 (87.5%) | 30/40 (75.0%) |
| False positives (C0, S8) | 0/10 | 0/10 |
| Unmanaged VM (S7) | 5/5 | 0/5 |
| Extra disk (S6, provider blind spot) | 0/5 | 0/5 |
| Recovered | 50/50 | 50/50 |

Audit duration is not comparable between the treatments: the refresh-only baseline runs `init` in a fresh
working copy on every audit, while tdgov reuses its working directory.

## Reporting

`analyze.py` prints Markdown tables that can be adapted for the paper. Report the hardware, Proxmox version,
Terraform/OpenTofu and provider versions, audit interval, number of repetitions and the random seed alongside
the results.
