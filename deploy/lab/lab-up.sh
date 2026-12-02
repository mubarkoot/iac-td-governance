#!/usr/bin/env bash
# Installs Proxmox VE inside the pve01 VM created by host-setup.sh.
# Runs on the lab host as the normal user (no sudo). Takes about 15-25 minutes.
#
#   ./lab-up.sh            # all stages
#   ./lab-up.sh 3          # re-run verification only
#
# Afterwards ~/tdgov-lab.env holds the lab credentials (Proxmox tokens, DNS TSIG key).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PVE="${PVE:-192.168.122.50}"
# Passed to pve-setup.sh on the node (see host-setup.sh / host-setup-lxd.sh for the values)
MGMT_GW="${MGMT_GW:-${PVE%.*}.1}"
DNS_SERVERS="${DNS_SERVERS:-$MGMT_GW}"
DATA_DISK="${DATA_DISK:-/dev/vdb}"
KEY="${KEY:-$HOME/.ssh/id_ed25519_lab}"
SSH=(ssh -F /dev/null -i "$KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=5
     -o ServerAliveInterval=15 "root@$PVE")
log() { printf '\n### %s\n' "$*"; }

wait_ssh() {
  local tries=0
  until "${SSH[@]}" true 2>/dev/null; do
    (( ++tries > 90 )) && { echo "pve01 not reachable over SSH after 15 min"; exit 1; }
    sleep 10
  done
}

reboot_and_wait() {
  "${SSH[@]}" 'systemctl reboot' || true
  sleep 20
  wait_ssh
}

# Run one stage detached (nohup) so a network change cannot kill it, then poll.
run_stage() {
  log "stage $1"
  "${SSH[@]}" "rm -f /root/stage$1.rc; nohup sh -c 'bash /root/pve-setup.sh $1 > /root/stage$1.log 2>&1; echo \$? > /root/stage$1.rc' >/dev/null 2>&1 &"
  until "${SSH[@]}" "test -f /root/stage$1.rc" 2>/dev/null; do sleep 15; done
  "${SSH[@]}" "tail -n 25 /root/stage$1.log"
  local rc; rc="$("${SSH[@]}" "cat /root/stage$1.rc")"
  [[ $rc == 0 ]] || { echo "stage $1 failed (rc=$rc); full log: ssh root@$PVE cat /root/stage$1.log"; exit 1; }
}

log "waiting for pve01 ($PVE)"
ssh-keygen -R "$PVE" >/dev/null 2>&1 || true
wait_ssh
# copy with ssh+cat (no dependency on the sftp subsystem, which minimal images may lack)
for f in "$HERE/pve-setup.sh" "$HERE/../proxmox-rbac.sh"; do
  "${SSH[@]}" "cat > /root/$(basename "$f")" < "$f"
done
"${SSH[@]}" "printf 'MGMT_IP=%s\nMGMT_GW=%s\nDNS_SERVERS=\"%s\"\nDATA_DISK=%s\n' $PVE $MGMT_GW '$DNS_SERVERS' $DATA_DISK > /root/pve-setup.env; cat /root/pve-setup.env"

if [[ ${1:-all} == all ]]; then
  if ! "${SSH[@]}" 'uname -r' | grep -q pve; then
    run_stage 1
    reboot_and_wait
  fi
  if [[ "$("${SSH[@]}" "cat /root/stage2.rc 2>/dev/null")" != 0 ]]; then
    run_stage 2
    ssh-keygen -R "$PVE" >/dev/null 2>&1 || true   # proxmox-ve regenerates nothing, but be safe
    reboot_and_wait
  fi
fi
run_stage 3

( umask 077; "${SSH[@]}" "cat /root/tdgov-lab.env" > "$HOME/tdgov-lab.env" )
chmod 600 "$HOME/tdgov-lab.env"
cat <<EOF

Proxmox lab is up.
  Web UI (from your laptop):  ssh -L 8006:$PVE:8006 $(whoami)@<this-host>   then https://localhost:8006
  Credentials:                $HOME/tdgov-lab.env
  Root shell on the node:     ssh -i $KEY root@$PVE
Next: follow deploy/lab/README.md, "Running the drift-injection experiment".
EOF
