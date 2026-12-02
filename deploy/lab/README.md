# Single-host Proxmox lab (nested virtualization)

This builds a one-node Proxmox VE 9 lab inside a KVM virtual machine on an ordinary Ubuntu server. It is enough to run the reference blueprint and the drift-injection experiment (`experiments/drift_injection`) without dedicated Proxmox hardware.

```
Ubuntu host (KVM, libvirt NAT 192.168.122.0/24)
└── pve01  192.168.122.50   Debian 13 + Proxmox VE 9, nested KVM
    ├── vmbr0 10.10.0.1/24  "public"  : tdgov-lb, tdgov-app1, tdgov-app2   (NAT)
    ├── vmbr1 10.20.0.1/24  "private" : tdgov-app1/2, tdgov-db            (NAT)
    ├── zfs-encrypted       ZFS aes-256-gcm on a separate thin data disk
    └── BIND9               zone lab.example.internal., RFC 2136 key tdgov-key
```

**Host requirements.**
- x86_64 CPU with virtualization extensions and nested KVM.
- About 32 GB RAM (pve01 takes 24 GB).
- 8 or more threads.
- About 150 GB free disk. Both disks are thin qcow2.

The layout matches the defaults in `blueprint/variables.tf`.

## 1. Host (once, with sudo)

```bash
sudo ./deploy/lab/host-setup.sh
```

This script:
- installs KVM, libvirt and virt-install;
- enables nested virtualization;
- reserves 192.168.122.50 for pve01;
- lets libvirt traffic through Docker's `FORWARD` policy, if Docker is installed;
- creates pve01 from the Debian 13 cloud image.

The script is safe to re-run. Overrides go in environment variables, such as `VM_RAM_MB=32768` or `DATA_DISK_GB=150`.

### 1b. Alternative without sudo (LXD + Docker groups)

If the lab user is in the `lxd` and `docker` groups but has no sudo, use `./deploy/lab/host-setup-lxd.sh` instead.

- pve01 becomes an LXD virtual machine. Nested KVM still works.
- Its NIC sits on a dedicated Docker bridge network (`labnet`, 192.168.125.0/24). Docker's firewall rules already let traffic out of its own bridges, so this works even when ufw drops forwarded traffic and DHCP on other bridges.
- The VM therefore has a static address and uses the LAN resolver.

Then run:

```bash
PVE=192.168.125.50 DNS_SERVERS="<LAN resolver> 1.1.1.1" \
  DATA_DISK=/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_lxd_data ./deploy/lab/lab-up.sh
```

The lab used for the paper was built this way on an AMD Ryzen 9 PRO 8945HS (16 threads, 59 GiB RAM) running Ubuntu 26.04, with Proxmox VE 9.3.1 on kernel 7.0.14-31-pve.

**Known issues the scripts handle.**
- Debian 13's AppArmor profile for `named` is rejected by the Proxmox 7.0 kernel. The profile is unloaded, which is acceptable in a lab only.
- A pending `interfaces.new` can replace the network configuration at boot, so it is removed.

## 2. Proxmox (no sudo, about 20 minutes)

```bash
./deploy/lab/lab-up.sh
```

This installs Proxmox VE in three stages, with reboots in between:
1. the Proxmox repository and kernel;
2. the Proxmox packages, bridges with NAT, encrypted ZFS storage, BIND9, the RBAC identities from `deploy/proxmox-rbac.sh`, and the API tokens;
3. verification.

It writes the credentials to `~/tdgov-lab.env`. That file holds the Proxmox API tokens and the DNS TSIG secret, so never commit it.

**Web UI.** Root has no password by default. Set one with `ssh -i ~/.ssh/id_ed25519_lab root@192.168.122.50 passwd`. Then tunnel from your laptop:

```bash
ssh -L 8006:192.168.122.50:8006 <user>@<host>
```

and open https://localhost:8006.

## 3. Running the drift-injection experiment

On the lab host, from the repository root:

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
# terraform (or tofu) and conftest on PATH
set -a; . ~/tdgov-lab.env; set +a
eval "$(ssh-agent)"; ssh-add ~/.ssh/id_ed25519_lab      # bpg/proxmox uploads snippets over SSH as root
export TDGOV_DB_ADMIN_PASSWORD="$(openssl rand -base64 24)"
cp config/tdgov.example.yaml tdgov.yaml
cp blueprint/terraform.tfvars.example blueprint/terraform.tfvars
```

**Lab-specific edits.**

`tdgov.yaml`:
- `ledger.backend: file`, or `make immudb-up` to use immudb;
- `proxmox.verify_tls: false`, because the lab certificate is self-signed;
- an approver list with keys from `tdgov keygen`.

`blueprint/terraform.tfvars`:
- `proxmox_node = "pve01"`;
- `proxmox_insecure_tls = true`;
- `admin_ssh_public_key = "<contents of ~/.ssh/id_ed25519_lab.pub>"`.

Then follow the normal pipeline: approve the baseline, then run `tdgov deploy`. After that, run both treatments:

```bash
python -m experiments.drift_injection.run_experiment --config tdgov.yaml --node pve01 \
    --treatment tdgov --reps 5 --interval 120 --max-audits 3 --out results/lab/drift_injection_tdgov.csv
python -m experiments.drift_injection.run_experiment --config tdgov.yaml --node pve01 \
    --treatment refresh-only --reps 5 --interval 120 --max-audits 3 --out results/lab/drift_injection_refresh-only.csv
```

**Report these with the results.**
- the host hardware;
- the fact that Proxmox ran nested;
- the Proxmox, Terraform or OpenTofu, and provider versions;
- the interval, number of repetitions and seed.

Nested virtualization slows guest boots but does not change what the provider reads from the API. Detection latency is bounded by the audit interval, not by guest speed.

## Removing the lab

```bash
sudo virsh destroy pve01; sudo virsh undefine pve01 --remove-all-storage
```
