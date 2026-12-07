# Reproducing the results of the paper

| Result in the paper | Needs | Command | Time |
|---|---|---|---|
| Unit tests (36) | Python 3.10+ | `make test` | seconds |
| Table 4, G1–G3, G5 and L1–L3, attacks A0–A7 | Python, Git ≥ 2.34 | `make tampering` | ~2 min |
| Table 4, G4 (platform-enforced review) | plus a local Gitea | `make tampering-gitea` | ~25 min |
| Integrity-check scalability (10–400 baselines) | Python | `make overhead` | ~5 min |
| Tables 5 and 6 from the recorded lab runs | Python | `make lab-tables` | seconds |
| Check that the reproduction matches | — | `make verify-results` | seconds |
| Drift injection (Tables 5 and 6) | Proxmox VE lab | `make reproduce-lab` | 5–12 h |

## One command (everything except the Proxmox lab)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-repro.txt && pip install --no-deps -e .
make reproduce            # tests, tampering, overhead, lab tables, comparison
```

or, with Docker:

```bash
docker build -f Dockerfile.repro -t tdgov-repro .
docker run --rm -v "$PWD/results/repro:/work/results/repro" tdgov-repro
```

`make verify-results` compares the reproduced detection matrix with
`results/paper/tampering.csv` and exits with an error on any difference. Detection
outcomes are deterministic, so they must match exactly; timings will differ by machine.

## Verifier G4 (Gitea)

G4 runs the Git attacks against a self-hosted Gitea whose `main` branch accepts
changes only through pull requests with two approvals. The reported run used
Gitea 1.27.3.

```bash
GITEA_BIN=/path/to/gitea experiments/tampering/gitea_up.sh /tmp/tdgov-gitea
. /tmp/tdgov-gitea/env.sh
make tampering-gitea
kill "$(cat /tmp/tdgov-gitea/gitea.pid)"
```

Gitea runs unprivileged on 127.0.0.1 with SQLite in the given directory.

## Drift injection on Proxmox VE

1. Build the lab as described in `deploy/lab/README.md`.
2. Approve and deploy the reference blueprint (`tdgov submit`, `tdgov approve`, `tdgov deploy`).
3. Copy `deploy/lab/lab-env.example.sh` to `~/lab-env.sh` and fill in the tokens.
4. Run:
   - `deploy/lab/run-drift.sh` for the 120 s interval (5 repetitions);
   - `deploy/lab/run-drift-intervals.sh` for 60 s (10 repetitions) and 300 s (3 repetitions).
5. Summarize with `python -m experiments.analyze <csv>`.

The recorded runs, their logs and their environments are in `results/lab/`.

## Pinned versions

- **Python packages:** `requirements-repro.txt`.
- **Lab:**
  - Proxmox VE 9.3.1;
  - OpenTofu 1.13.11;
  - conftest 0.71.1;
  - bpg/proxmox 0.125.0.

  See `results/lab/ENVIRONMENT.md`.
- **Tampering runs:** Git 2.41.0 and Gitea 1.27.3. See `results/paper/ENVIRONMENT.md`.
