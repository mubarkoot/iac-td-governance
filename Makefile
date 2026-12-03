.PHONY: install test lint policy-test tf-validate check immudb-up scalability drift analyze \
        reproduce tampering tampering-gitea overhead lab-tables verify-results reproduce-lab

install:
	pip install -e ".[immudb,dev]"

test:
	pytest -q

lint:
	ruff check tdgov experiments tests

policy-test:
	opa test policies -v

tf-validate:
	cd blueprint && terraform fmt -check -recursive && terraform init -backend=false -input=false >/dev/null && terraform validate

check: lint test policy-test tf-validate

immudb-up:
	docker compose up -d immudb

scalability:
	python -m experiments.scalability.run_scalability --sizes 10 50 100 200 400 --reps 3 --out results/scalability.csv
	python -m experiments.analyze --scalability results/scalability.csv

drift:
	python -m experiments.drift_injection.run_experiment --config tdgov.yaml --node $(NODE) --reps 5 --interval 120 --out results/drift_injection.csv

analyze:
	python -m experiments.analyze results/drift_injection.csv

# ------------------------------------------------------------- reproduction
# One command for every result that needs no Proxmox lab (see docs/REPRODUCE.md).
REPRO ?= results/repro

reproduce: test tampering overhead lab-tables verify-results

tampering:
	mkdir -p $(REPRO)
	python -m experiments.tampering.run_tampering --reps 10 --out $(REPRO)/tampering.csv

# G4 additionally needs a local Gitea: GITEA_BIN=... experiments/tampering/gitea_up.sh
tampering-gitea:
	mkdir -p $(REPRO)
	python -m experiments.tampering.run_tampering --with-gitea --reps 10 --out $(REPRO)/tampering_gitea.csv

overhead:
	mkdir -p $(REPRO)
	python -m experiments.tampering.run_tampering --overhead --reps 5 --sizes 10 50 100 200 400 \
	  --out $(REPRO)/integrity_overhead.csv

lab-tables:
	python -m experiments.analyze results/lab/drift_injection_tdgov.csv
	python -m experiments.analyze results/lab/drift_injection_refresh-only.csv

verify-results:
	python -m experiments.compare results/paper/tampering.csv $(REPRO)/tampering.csv

# Drift injection on a dedicated Proxmox VE lab (several hours; see deploy/lab/README.md).
reproduce-lab:
	bash deploy/lab/run-drift.sh
