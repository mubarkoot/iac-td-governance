# Copy to ~/lab-env.sh and fill in; sourced by run-drift.sh and run-drift-intervals.sh.
# Never commit the filled-in copy.
set -a
PROXMOX_VE_ENDPOINT=https://192.168.125.50:8006/            # pve01
PROXMOX_VE_API_TOKEN='tdgov-pipeline@pve!deploy=<secret>'    # pipeline: write access to the blueprint pool
TDGOV_AUDITOR_API_TOKEN='tdgov-auditor@pve!audit=<secret>'   # auditor: read-only (unmanaged-VM scan)
TDGOV_INJECTOR_API_TOKEN='lab-operator@pve!inject=<secret>'  # out-of-band "engineer" used by the experiment
set +a
export PATH="$HOME/.local/bin:$PATH"                          # tofu, conftest
export TF_PLUGIN_CACHE_DIR="$HOME/.terraform.d/plugin-cache"
[ -f ~/.tdgov-db-password ] || (umask 077; openssl rand -base64 24 > ~/.tdgov-db-password)
export TDGOV_DB_ADMIN_PASSWORD="$(cat ~/.tdgov-db-password)"
cd ~/iac-td-governance
