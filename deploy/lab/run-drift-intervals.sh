#!/bin/bash
# v14: drift-injection replication at 60 s (10 reps) and 300 s (3 reps), both treatments.
. "${LAB_ENV:-$HOME/lab-env.sh}"  # PATH, Proxmox tokens, DB password; see lab-env.example.sh
OUT=results/lab/intervals; mkdir -p $OUT
{ date -u +"started: %Y-%m-%dT%H:%M:%SZ"; echo "tdgov commit: $(git rev-parse --short HEAD) + working tree (same as the 120 s run)";
  echo "settings: A) interval=60s reps=10 max_audits=3 seed=43; B) interval=300s reps=3 max_audits=2 seed=44; ledger=file"; } > $OUT/ENVIRONMENT.md
run() { I=$1; R=$2; M=$3; S=$4
  for T in tdgov refresh-only; do
    python -m experiments.drift_injection.run_experiment --config tdgov.yaml --node pve01 --treatment $T \
      --reps $R --interval $I --max-audits $M --seed $S --out $OUT/drift_${I}s_$T.csv \
      2>&1 | grep -vE "InsecureRequest|warnings.warn" >> $OUT/run_${I}s_$T.log
    echo "$T ${I}s rc=${PIPESTATUS[0]} $(date -u +%H:%M:%S)" >> $OUT/progress.txt
  done; }
run 60 10 3 43
run 300 3 2 44
date -u +"finished: %Y-%m-%dT%H:%M:%SZ" >> $OUT/ENVIRONMENT.md
