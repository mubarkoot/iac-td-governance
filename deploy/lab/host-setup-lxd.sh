#!/usr/bin/env bash
# Sudo-free alternative to host-setup.sh, for hosts where the lab user is in the
# 'lxd' and 'docker' groups but has no password-less sudo.
#
# The pve01 VM is an LXD virtual machine (QEMU/KVM, host CPU model, so nested
# virtualization works when the host's kvm module has nested=1). Its NIC is
# attached to a dedicated Docker bridge network ("labnet", 192.168.125.0/24):
# Docker's own firewall rules already permit forwarding and NAT for its bridges,
# so the VM reaches the internet even when ufw drops forwarded traffic and DHCP
# on other bridges. The VM therefore uses a static address and the LAN resolver.
#
#   ./host-setup-lxd.sh
#   PVE=192.168.125.50 DNS_SERVERS="10.50.0.1 1.1.1.1" \
#     DATA_DISK=/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_lxd_data ./lab-up.sh
set -euo pipefail

VM_NAME="${VM_NAME:-pve01}"
VM_IP="${VM_IP:-192.168.125.50}"
NET_SUBNET="${NET_SUBNET:-192.168.125.0/24}"
NET_GW="${NET_GW:-192.168.125.1}"
DNS_SERVERS="${DNS_SERVERS:-$(resolvectl status 2>/dev/null | awk '/Current DNS Server/{print $4; exit}') 1.1.1.1}"
VM_VCPUS="${VM_VCPUS:-12}"
VM_RAM="${VM_RAM:-24GiB}"
OS_DISK="${OS_DISK:-40GiB}"
DATA_DISK="${DATA_DISK:-120GiB}"
log() { printf '\n==> %s\n' "$*"; }

log "LXD (initialised with a dir storage pool if it is not yet)"
lxc storage show default >/dev/null 2>&1 || lxc storage create default dir

log "Docker bridge network 'labnet' ($NET_SUBNET); Docker hands out only the lower half"
docker network inspect labnet >/dev/null 2>&1 || \
  docker network create --driver bridge --subnet "$NET_SUBNET" --gateway "$NET_GW" \
    --ip-range "${NET_SUBNET%.*}.0/25" -o com.docker.network.bridge.name=labnet0 \
    --label purpose=proxmox-lab labnet

KEY="$HOME/.ssh/id_ed25519_lab"
[[ -f $KEY ]] || ssh-keygen -q -t ed25519 -N '' -C "$(whoami)@lab" -f "$KEY"

if lxc info "$VM_NAME" >/dev/null 2>&1; then
  echo "$VM_NAME exists; skipping creation"
else
  log "LXD VM $VM_NAME (Debian 13, $VM_VCPUS vCPU, $VM_RAM)"
  KEYS="$( { cat "$KEY.pub"; grep -hE '^(ssh-|ecdsa-)' "$HOME/.ssh/authorized_keys" 2>/dev/null; } | sort -u | sed 's/^/  - /')"
  DNS_LINES="$(for d in $DNS_SERVERS; do echo "        DNS=$d"; done)"
  UD="#cloud-config
disable_root: false
ssh_pwauth: false
manage_etc_hosts: false
ssh_authorized_keys:
$KEYS
write_files:
  - path: /etc/cloud/cloud.cfg.d/99-disable-network-config.cfg
    content: 'network: {config: disabled}'
  - path: /etc/systemd/network/10-static.network
    content: |
        [Match]
        Name=enp5s0
        [Network]
        Address=$VM_IP/24
        Gateway=$NET_GW
$DNS_LINES
  - path: /etc/hosts
    content: |
        127.0.0.1 localhost
        $VM_IP $VM_NAME.lab.internal $VM_NAME
runcmd:
  - rm -f /etc/systemd/network/10-cloud-init-*.network
  - networkctl reload
  - sleep 5
  - DEBIAN_FRONTEND=noninteractive apt-get update -q
  - DEBIAN_FRONTEND=noninteractive apt-get install -y -q openssh-server
"
  lxc init images:debian/13/cloud "$VM_NAME" --vm \
    -c limits.cpu="$VM_VCPUS" -c limits.memory="$VM_RAM" -c boot.mode=uefi-nosecureboot \
    -c boot.autostart=true -c user.user-data="$UD" -d root,size="$OS_DISK"
  lxc config device remove "$VM_NAME" eth0 2>/dev/null || true
  lxc config device add "$VM_NAME" eth0 nic nictype=bridged parent=labnet0 name=eth0
  lxc storage volume create default "$VM_NAME-data" --type=block size="$DATA_DISK"
  lxc config device add "$VM_NAME" data disk pool=default source="$VM_NAME-data"
  lxc start "$VM_NAME"
fi

cat <<EOF

$VM_NAME is booting at $VM_IP. Next:
  PVE=$VM_IP DNS_SERVERS="$DNS_SERVERS" \\
    DATA_DISK=/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_lxd_data ./lab-up.sh
EOF
