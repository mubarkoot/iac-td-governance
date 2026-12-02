#!/usr/bin/env bash
# Lab host setup: creates a nested Proxmox VE node ("pve01") as a KVM guest on
# an Ubuntu host. Run ONCE on the host, as the user who will drive the lab:
#
#   sudo ./host-setup.sh
#
# What it does
#   1. installs KVM/libvirt/virt-install and adds $SUDO_USER to libvirt + kvm
#   2. enables nested virtualization (kvm_amd / kvm_intel nested=1)
#   3. reserves 192.168.122.50 for pve01 on libvirt's default NAT network
#   4. lets libvirt traffic through Docker's FORWARD policy (DOCKER-USER)
#   5. downloads the Debian 13 cloud image and creates pve01 with
#      host-passthrough CPU, an OS disk and a separate data disk (for ZFS)
#
# It does NOT install Proxmox; lab-up.sh does that over SSH, unprivileged.
# Safe to re-run: every step checks whether it is already done.
set -euo pipefail

VM_NAME="${VM_NAME:-pve01}"
VM_IP="${VM_IP:-192.168.122.50}"
VM_MAC="${VM_MAC:-52:54:00:7d:00:50}"
VM_VCPUS="${VM_VCPUS:-12}"
VM_RAM_MB="${VM_RAM_MB:-24576}"
OS_DISK_GB="${OS_DISK_GB:-40}"
DATA_DISK_GB="${DATA_DISK_GB:-120}"     # thin (qcow2); ZFS pool for the blueprint's VMs
IMG_URL="${IMG_URL:-https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2}"
IMG_DIR=/var/lib/libvirt/images

[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }
LAB_USER="${SUDO_USER:?run with sudo from the lab user account}"
LAB_HOME="$(getent passwd "$LAB_USER" | cut -d: -f6)"
log() { printf '\n==> %s\n' "$*"; }

log "1/5 packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst \
  cpu-checker curl
usermod -aG libvirt,kvm "$LAB_USER"
systemctl enable --now libvirtd
kvm-ok

log "2/5 nested virtualization"
if grep -q AuthenticAMD /proc/cpuinfo; then MOD=kvm_amd; else MOD=kvm_intel; fi
echo "options $MOD nested=1" > /etc/modprobe.d/kvm-nested.conf
echo "nested ($MOD): $(cat /sys/module/$MOD/parameters/nested)"

log "3/5 libvirt default network + DHCP reservation for $VM_NAME"
virsh net-info default >/dev/null 2>&1 || virsh net-define /usr/share/libvirt/networks/default.xml
virsh net-autostart default
virsh net-info default | grep -q 'Active:.*yes' || virsh net-start default
if ! virsh net-dumpxml default | grep -q "$VM_MAC"; then
  virsh net-update default add ip-dhcp-host \
    "<host mac='$VM_MAC' name='$VM_NAME' ip='$VM_IP'/>" --live --config
fi

log "4/5 Docker forwarding exception for virbr0"
# Docker sets the iptables FORWARD policy to DROP, which silently breaks NAT for
# libvirt guests. DOCKER-USER is the chain Docker reserves for local rules.
cat > /usr/local/sbin/libvirt-docker-forward.sh <<'EOF'
#!/bin/sh
iptables -n -L DOCKER-USER >/dev/null 2>&1 || exit 0
for dir in -i -o; do
  iptables -C DOCKER-USER $dir virbr0 -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER $dir virbr0 -j ACCEPT
done
EOF
chmod 755 /usr/local/sbin/libvirt-docker-forward.sh
cat > /etc/systemd/system/libvirt-docker-forward.service <<'EOF'
[Unit]
Description=Allow libvirt (virbr0) traffic through Docker's FORWARD policy
After=docker.service libvirtd.service
Wants=docker.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/libvirt-docker-forward.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now libvirt-docker-forward.service

log "5/5 Debian 13 VM $VM_NAME"
if virsh dominfo "$VM_NAME" >/dev/null 2>&1; then
  echo "$VM_NAME already exists; skipping creation"
else
  BASE="$IMG_DIR/debian-13-genericcloud-amd64.qcow2"
  [[ -f $BASE ]] || curl -fL --retry 3 -o "$BASE" "$IMG_URL"
  qemu-img create -q -f qcow2 -F qcow2 -b "$BASE" "$IMG_DIR/$VM_NAME-os.qcow2" "${OS_DISK_GB}G"
  qemu-img create -q -f qcow2 "$IMG_DIR/$VM_NAME-data.qcow2" "${DATA_DISK_GB}G"

  # SSH access: the lab user's key (generated if missing) plus every key already
  # authorized for the lab user on this host.
  KEY="$LAB_HOME/.ssh/id_ed25519_lab"
  [[ -f $KEY ]] || sudo -u "$LAB_USER" ssh-keygen -q -t ed25519 -N '' -C "$LAB_USER@lab" -f "$KEY"
  KEYS="$( { cat "$KEY.pub"; grep -hE '^(ssh-|ecdsa-)' "$LAB_HOME/.ssh/authorized_keys" 2>/dev/null; } | sort -u)"

  UD="$(mktemp)"
  {
    echo "#cloud-config"
    echo "hostname: $VM_NAME"
    echo "fqdn: $VM_NAME.lab.internal"
    echo "manage_etc_hosts: false"
    echo "disable_root: false"
    echo "ssh_pwauth: false"
    # disable_root: false gives root the same keys as the default user.
    echo "ssh_authorized_keys:"
    while read -r k; do printf '  - "%s"\n' "$k"; done <<< "$KEYS"
    echo "write_files:"
    echo "  - path: /etc/hosts"
    echo "    content: |"
    echo "      127.0.0.1 localhost"
    echo "      $VM_IP $VM_NAME.lab.internal $VM_NAME"
  } > "$UD"

  virt-install --name "$VM_NAME" \
    --memory "$VM_RAM_MB" --vcpus "$VM_VCPUS" --cpu host-passthrough \
    --osinfo detect=on,require=off \
    --disk "path=$IMG_DIR/$VM_NAME-os.qcow2,bus=virtio,discard=unmap" \
    --disk "path=$IMG_DIR/$VM_NAME-data.qcow2,bus=virtio,discard=unmap" \
    --network "network=default,model=virtio,mac=$VM_MAC" \
    --import --cloud-init "user-data=$UD" \
    --graphics none --noautoconsole
  virsh autostart "$VM_NAME"
  rm -f "$UD"
fi

cat <<EOF

Done. $VM_NAME is booting at $VM_IP (Debian 13, not yet Proxmox).
Next, WITHOUT sudo:   ./lab-up.sh
Lab SSH key:          $LAB_HOME/.ssh/id_ed25519_lab
(Log out and back in once so that '$LAB_USER' picks up the libvirt group.)
EOF
