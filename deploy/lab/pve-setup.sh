#!/usr/bin/env bash
# Turns the Debian 13 VM "pve01" into a single-node Proxmox VE 9 lab for the
# tdgov reference blueprint. Runs as root INSIDE the VM; lab-up.sh copies it in
# and calls it once per stage (the VM reboots between stages).
#
#   stage 1  Proxmox repository + Proxmox kernel             -> reboot
#   stage 2  proxmox-ve, networking (vmbr0/vmbr1 + NAT),
#            encrypted ZFS storage, BIND9 with RFC 2136 key,
#            RBAC identities and API tokens                   -> reboot
#   stage 3  verification only
#
# Layout matches blueprint/variables.tf defaults:
#   vmbr0 10.10.0.1/24 "public" segment   (LB, app servers)
#   vmbr1 10.20.0.1/24 "private" segment  (app servers, database)
#   storage "zfs-encrypted" (ZFS, aes-256-gcm), snippets + images on "local"
#   DNS zone lab.example.internal. with dynamic updates (TSIG key tdgov-key)
set -euo pipefail

STAGE="${1:?usage: pve-setup.sh 1|2|3}"
[[ -f /root/pve-setup.env ]] && . /root/pve-setup.env   # written by lab-up.sh
MGMT_IP="${MGMT_IP:-192.168.122.50}"
MGMT_GW="${MGMT_GW:-192.168.122.1}"
DATA_DISK="${DATA_DISK:-/dev/vdb}"
DNS_SERVERS="${DNS_SERVERS:-$MGMT_GW}"   # upstream resolvers for the node itself
DNS_ZONE="${DNS_ZONE:-lab.example.internal}"
OUT=/root/tdgov-lab.env          # credentials for the lab; copied to the host by lab-up.sh
export DEBIAN_FRONTEND=noninteractive
log() { printf '\n==> [stage %s] %s\n' "$STAGE" "$*"; }

stage1() {
  log "Proxmox VE 9 repository (no-subscription)"
  apt-get update -q
  apt-get install -y -q curl ca-certificates gnupg
  curl -fsSL -o /usr/share/keyrings/proxmox-archive-keyring.gpg \
    https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg
  sha256sum /usr/share/keyrings/proxmox-archive-keyring.gpg
  cat > /etc/apt/sources.list.d/proxmox.sources <<'EOF'
Types: deb
URIs: http://download.proxmox.com/debian/pve
Suites: trixie
Components: pve-no-subscription
Signed-By: /usr/share/keyrings/proxmox-archive-keyring.gpg
EOF
  apt-get update -q
  apt-get full-upgrade -y -q
  log "Proxmox kernel"
  apt-get install -y -q proxmox-default-kernel
}

stage2() {
  uname -r | grep -q pve || { echo "not running a Proxmox kernel; run stage 1 and reboot first"; exit 1; }
  NIC="$(ip -o route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1); exit}}')"

  log "proxmox-ve"
  echo "postfix postfix/main_mailer_type select Local only" | debconf-set-selections
  echo "postfix postfix/mailname string $(hostname -f)" | debconf-set-selections
  apt-get install -y -q proxmox-ve postfix open-iscsi chrony bind9 bind9-utils bind9-dnsutils
  apt-get remove -y -q $(dpkg-query -W -f='${Package}\n' 'linux-image-*' 2>/dev/null) os-prober 2>/dev/null || true
  update-grub
  rm -f /etc/apt/sources.list.d/pve-enterprise.sources /etc/apt/sources.list.d/ceph.sources \
        /etc/apt/sources.list.d/pve-enterprise.list /etc/apt/sources.list.d/ceph.list

  log "networking: $NIC static $MGMT_IP, vmbr0/vmbr1 with NAT"
  echo 'network: {config: disabled}' > /etc/cloud/cloud.cfg.d/99-disable-network-config.cfg
  rm -f /etc/netplan/*.yaml /etc/network/interfaces.d/50-cloud-init* /etc/systemd/network/*.network
  systemctl disable systemd-networkd.service systemd-networkd.socket 2>/dev/null || true
  cat > /etc/network/interfaces <<EOF
auto lo
iface lo inet loopback

auto $NIC
iface $NIC inet static
    address $MGMT_IP/24
    gateway $MGMT_GW

# "public" segment of the reference blueprint (no physical port; NAT to $NIC)
auto vmbr0
iface vmbr0 inet static
    address 10.10.0.1/24
    bridge-ports none
    bridge-stp off
    bridge-fd 0
    post-up   iptables -t nat -A POSTROUTING -s 10.10.0.0/24 -o $NIC -j MASQUERADE
    post-down iptables -t nat -D POSTROUTING -s 10.10.0.0/24 -o $NIC -j MASQUERADE

# "private" segment (database subnet); NAT only so cloud-init can install packages
auto vmbr1
iface vmbr1 inet static
    address 10.20.0.1/24
    bridge-ports none
    bridge-stp off
    bridge-fd 0
    post-up   iptables -t nat -A POSTROUTING -s 10.20.0.0/24 -o $NIC -j MASQUERADE
    post-down iptables -t nat -D POSTROUTING -s 10.20.0.0/24 -o $NIC -j MASQUERADE
EOF
  # pvenetcommit replaces interfaces with a pending interfaces.new at boot; drop any
  # left over from the package installation so the file above is the one used.
  rm -f /etc/network/interfaces.new
  echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/90-lab-forward.conf
  sysctl -q -p /etc/sysctl.d/90-lab-forward.conf
  systemctl disable --now systemd-resolved 2>/dev/null || true
  rm -f /etc/resolv.conf
  { echo "search lab.internal"; for d in $DNS_SERVERS; do echo "nameserver $d"; done; } > /etc/resolv.conf

  log "encrypted ZFS storage 'zfs-encrypted' on $DATA_DISK"
  if ! zpool list tank >/dev/null 2>&1; then
    zpool create -f -o ashift=12 -O compression=lz4 tank "$DATA_DISK"
  fi
  if ! zfs list tank/encrypted >/dev/null 2>&1; then
    install -m 600 /dev/null /etc/zfs/tank-encrypted.key
    head -c 32 /dev/urandom > /etc/zfs/tank-encrypted.key
    zfs create -o encryption=aes-256-gcm -o keyformat=raw \
      -o keylocation=file:///etc/zfs/tank-encrypted.key tank/encrypted
  fi
  cat > /etc/systemd/system/zfs-load-key-tank.service <<'EOF'
[Unit]
Description=Load encryption key for tank/encrypted
DefaultDependencies=no
After=zfs-import.target
Before=zfs-mount.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'zfs get -H -o value keystatus tank/encrypted | grep -qx available || zfs load-key tank/encrypted'

[Install]
WantedBy=zfs-mount.service
EOF
  systemctl daemon-reload
  systemctl enable zfs-load-key-tank.service
  pvesm status | grep -q '^zfs-encrypted' || \
    pvesm add zfspool zfs-encrypted --pool tank/encrypted --content images,rootdir --sparse 1
  pvesm set local --content iso,vztmpl,backup,snippets,import

  log "BIND9 zone $DNS_ZONE with RFC 2136 updates"
  [[ -f /etc/bind/tdgov.key ]] || tsig-keygen -a hmac-sha256 tdgov-key > /etc/bind/tdgov.key
  chown root:bind /etc/bind/tdgov.key; chmod 640 /etc/bind/tdgov.key
  cat > /etc/bind/named.conf.local <<EOF
include "/etc/bind/tdgov.key";
zone "$DNS_ZONE" {
    type master;
    file "/var/lib/bind/db.$DNS_ZONE";
    allow-update { key tdgov-key; };
};
EOF
  cat > /etc/bind/named.conf.options <<EOF
options {
    directory "/var/cache/bind";
    listen-on { 127.0.0.1; $MGMT_IP; 10.10.0.1; };
    listen-on-v6 { none; };
    recursion no;
    dnssec-validation auto;
};
EOF
  if [[ ! -f /var/lib/bind/db.$DNS_ZONE ]]; then
    cat > /var/lib/bind/db.$DNS_ZONE <<EOF
\$TTL 300
@   IN SOA pve01.$DNS_ZONE. hostmaster.$DNS_ZONE. ( 1 3600 600 86400 300 )
    IN NS  pve01.$DNS_ZONE.
pve01 IN A $MGMT_IP
EOF
    chown bind:bind /var/lib/bind/db.$DNS_ZONE
  fi
  named-checkconf
  # Debian 13's AppArmor userspace and the Proxmox 7.0 kernel disagree on unix-socket
  # rules ("failed protocol match"), so named cannot call sd_notify and times out at
  # start even with explicit allow rules. Lab only: unload the named profile.
  ln -sf /etc/apparmor.d/usr.sbin.named /etc/apparmor.d/disable/usr.sbin.named
  apparmor_parser -R /etc/apparmor.d/usr.sbin.named 2>/dev/null || true
  systemctl enable bind9 2>/dev/null || systemctl enable named
  systemctl restart bind9 2>/dev/null || systemctl restart named

  log "RBAC identities and API tokens"
  POOL=tdgov-reference-web-stack STORAGE=zfs-encrypted bash /root/proxmox-rbac.sh
  token() {  # user tokenid -> "user!tokenid=secret"
    pveum user token remove "$1" "$2" >/dev/null 2>&1 || true
    local v; v="$(pveum user token add "$1" "$2" --privsep 0 --output-format json | python3 -c 'import json,sys;print(json.load(sys.stdin)["value"])')"
    echo "$1!$2=$v"
  }
  SECRET="$(awk -F'"' '/secret/{print $2}' /etc/bind/tdgov.key)"
  umask 077
  cat > "$OUT" <<EOF
# tdgov lab credentials (lab only; never commit). Source with: set -a; . ./tdgov-lab.env; set +a
PROXMOX_VE_ENDPOINT=https://$MGMT_IP:8006/
PROXMOX_VE_API_TOKEN=$(token tdgov-pipeline@pve deploy)
TDGOV_AUDITOR_API_TOKEN=$(token tdgov-auditor@pve audit)
# Out-of-band "operator" token used only by the drift injector (bypasses the pipeline on purpose)
TDGOV_INJECTOR_API_TOKEN=$(token root@pam inject)
DNS_UPDATE_SERVER=$MGMT_IP
DNS_UPDATE_KEYNAME=tdgov-key.
DNS_UPDATE_KEYALGORITHM=hmac-sha256
DNS_UPDATE_KEYSECRET=$SECRET
EOF
  echo "credentials written to $OUT"
}

stage3() {
  log "verification"
  pveversion
  ip -br addr show | grep -E 'vmbr|UP'
  pvesm status
  zfs get -H -o name,property,value encryption,keystatus tank/encrypted
  dig +short @127.0.0.1 pve01.$DNS_ZONE
  pveum user list --output-format json | python3 -c 'import json,sys;print([u["userid"] for u in json.load(sys.stdin)])'
  echo "nested KVM in pve01: $(ls /dev/kvm 2>/dev/null || echo MISSING)"
  ping -c1 -W3 deb.debian.org >/dev/null && echo "internet: ok"
}

"stage$STAGE"
