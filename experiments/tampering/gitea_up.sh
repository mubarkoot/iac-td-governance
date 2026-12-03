#!/usr/bin/env bash
# Start a throw-away Gitea on 127.0.0.1:3000 for verifier G4 of the tampering experiment.
# Runs unprivileged with SQLite in a scratch directory; prints the variables to export.
#
#   GITEA_BIN=/path/to/gitea experiments/tampering/gitea_up.sh [workdir]
#   eval "$(cat <workdir>/env.sh)"
#   python -m experiments.tampering.run_tampering --with-gitea --reps 10 --out results/tampering.csv
#
# Stop it with: kill "$(cat <workdir>/gitea.pid)"
set -euo pipefail
GITEA=${GITEA_BIN:-gitea}
DIR=${1:-${TMPDIR:-/tmp}/tdgov-gitea}
PORT=${GITEA_PORT:-3000}
mkdir -p "$DIR"/{repos,log,data}
CONF="$DIR/app.ini"
if [ ! -f "$CONF" ]; then
  cat > "$CONF" <<EOF
APP_NAME = tdgov-experiment
RUN_MODE = prod
WORK_PATH = $DIR

[database]
DB_TYPE = sqlite3
PATH = $DIR/data/gitea.db

[server]
HTTP_ADDR = 127.0.0.1
HTTP_PORT = $PORT
ROOT_URL = http://127.0.0.1:$PORT/
DISABLE_SSH = true
OFFLINE_MODE = true
APP_DATA_PATH = $DIR/data

[repository]
ROOT = $DIR/repos

[security]
INSTALL_LOCK = true
SECRET_KEY = $("$GITEA" generate secret SECRET_KEY)
INTERNAL_TOKEN = $("$GITEA" generate secret INTERNAL_TOKEN)

[oauth2]
JWT_SECRET = $("$GITEA" generate secret JWT_SECRET)

[service]
DISABLE_REGISTRATION = true

[log]
MODE = file
ROOT_PATH = $DIR/log
LEVEL = Warn
EOF
fi
"$GITEA" --config "$CONF" --work-path "$DIR" migrate >/dev/null
PW=$(openssl rand -hex 16)
"$GITEA" --config "$CONF" --work-path "$DIR" admin user create --admin --username tdgov-admin \
  --password "$PW" --email admin@example.org --must-change-password=false >/dev/null 2>&1 || \
"$GITEA" --config "$CONF" --work-path "$DIR" admin user change-password --username tdgov-admin \
  --password "$PW" --must-change-password=false >/dev/null
nohup "$GITEA" --config "$CONF" --work-path "$DIR" web >"$DIR/log/stdout.log" 2>&1 &
echo $! > "$DIR/gitea.pid"
for _ in $(seq 1 60); do curl -fs "http://127.0.0.1:$PORT/api/v1/version" >/dev/null && break; sleep 1; done
TOKEN=$("$GITEA" --config "$CONF" --work-path "$DIR" admin user generate-access-token --username tdgov-admin \
  --token-name "exp-$(date +%s)" --scopes all --raw)
cat > "$DIR/env.sh" <<EOF
export TDGOV_GITEA_URL=http://127.0.0.1:$PORT
export TDGOV_GITEA_ADMIN=tdgov-admin
export TDGOV_GITEA_TOKEN=$TOKEN
export TDGOV_GITEA_VERSION=$("$GITEA" --version | awk '{print $3}')
EOF
chmod 600 "$DIR/env.sh"
echo "Gitea running (pid $(cat "$DIR/gitea.pid")); variables in $DIR/env.sh"
