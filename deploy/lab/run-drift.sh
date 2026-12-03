#!/bin/bash
# Full drift-injection experiment on the nested Proxmox lab (both treatments).
. "${LAB_ENV:-$HOME/lab-env.sh}"  # PATH, Proxmox tokens, DB password; see lab-env.example.sh
OUT=results/lab; mkdir -p $OUT
{
  echo "# Environment"; date -u +"started: %Y-%m-%dT%H:%M:%SZ"
  echo "host: $(lscpu | sed -n "s/^Model name: *//p"), $(nproc) threads, $(free -g | awk "/Mem/{print \$2}") GiB, $(lsb_release -ds), kernel $(uname -r)"
  echo "nested: LXD $(lxc version | sed -n "s/Server version: //p") VM, 12 vCPU, 24 GiB"
  ssh -F /dev/null -i ~/.ssh/id_ed25519_lab root@192.168.125.50 "echo proxmox: \$(pveversion)"
  echo "opentofu: $(tofu version | head -1)"; echo "conftest: $(conftest --version | head -1)"
  echo "provider: $(grep -A1 "bpg/proxmox" .tdgov/work/audit-*/.terraform.lock.hcl | grep version | head -1 | tr -s " ")"
  echo "python: $(python --version)"; echo "tdgov commit: $(git rev-parse --short HEAD) + working tree"
  echo "settings: reps=5 interval=120s max_audits=3 seed=42 ledger=file"
} > $OUT/ENVIRONMENT.md 2>&1
for T in tdgov refresh-only; do
  python -m experiments.drift_injection.run_experiment --config tdgov.yaml --node pve01 --treatment $T \
    --reps 5 --interval 120 --max-audits 3 --seed 42 --out $OUT/drift_injection_$T.csv \
    2>&1 | grep -vE "InsecureRequest|warnings.warn" >> $OUT/run_$T.log
done
date -u +"finished: %Y-%m-%dT%H:%M:%SZ" >> $OUT/ENVIRONMENT.md
