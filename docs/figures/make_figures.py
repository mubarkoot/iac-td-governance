"""Figures 2-5 of the paper (vector PDF + 300-dpi PNG). Usage: python docs/figures/make_figures.py docs/figures"""
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Polygon, Rectangle
from matplotlib.lines import Line2D

OUT = sys.argv[1]
plt.rcParams.update({"font.family": "Arial", "font.size": 9, "pdf.fonttype": 42, "svg.fonttype": "none"})

# muted, print- and colour-blind-safe palette (fill, edge)
C = {
    "people": ("#E6EEF8", "#2F5597"),
    "tool":   ("#E8F3EA", "#2E7D4F"),
    "ledger": ("#FCEEDD", "#B85C00"),
    "prov":   ("#F1E9F5", "#6A3D8F"),
    "ext":    ("#F4F4F4", "#606060"),
    "bad":    ("#FBE3E3", "#B22222"),
    "ok":     ("#E3F1E6", "#2E7D4F"),
}
INK = "#222222"
FS = [1.0]  # global font scale for the current figure
RED = "#B22222"


def canvas(w, h, W, H, fs=1.0):
    FS[0] = fs
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, kind, title=None, lines=(), tsize=9.5, lsize=8, r=1.2, lw=1.2, dashed=False,
        title_top=True, align="center", fc=None, z=2):
    f, e = C[kind]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc or f, ec=e, lw=lw, ls=(0, (4, 2)) if dashed else "-", zorder=z))
    cx = x + w / 2 if align == "center" else x + 1.2
    ha = "center" if align == "center" else "left"
    if title and title_top and not lines:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=tsize, weight="bold",
                color=e, zorder=z + 1)
        return
    yy = y + h - 1.6
    if title:
        ax.text(cx, yy, title, ha=ha, va="top", fontsize=tsize, weight="bold", color=e, zorder=z + 1)
        yy -= tsize * FS[0] * 0.2 + 0.9
    for ln in lines:
        ax.text(cx, yy, ln, ha=ha, va="top", fontsize=lsize, color=INK, zorder=z + 1)
        yy -= lsize * FS[0] * 0.19 + 0.45


def group(ax, x, y, w, h, kind, label, lsize=9.5):
    f, e = C[kind]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.6",
                                fc=f, ec=e, lw=1.0, alpha=0.55, zorder=0))
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.6",
                                fc="none", ec=e, lw=1.1, zorder=1))
    ax.text(x + 1.2, y + h - 1.0, label, ha="left", va="top", fontsize=lsize, weight="bold", color=e, zorder=3)


def arrow(ax, pts, color=INK, lw=1.1, dashed=False, head=True, both=False, z=4):
    xs, ys = zip(*pts)
    ls = (0, (4, 2.5)) if dashed else "-"
    if len(pts) > 2:
        ax.plot(xs[:-1], ys[:-1], color=color, lw=lw, ls=ls, zorder=z, solid_capstyle="butt")
    style = "<|-|>" if both else ("-|>" if head else "-")
    ax.annotate("", xy=pts[-1], xytext=pts[-2],
                arrowprops=dict(arrowstyle=style, color=color, lw=lw, ls=ls, shrinkA=0, shrinkB=0,
                                mutation_scale=11), zorder=z)


def badge(ax, x, y, n, color=INK, r=1.25):
    r = r * FS[0] ** 0.8
    ax.add_patch(Circle((x, y), r, fc="white", ec=color, lw=1.0, zorder=6))
    ax.text(x, y - 0.05, str(n), ha="center", va="center", fontsize=7.5, weight="bold", color=color, zorder=7)


def label(ax, x, y, s, size=7.6, color="#444444", ha="center", va="center", style="italic", z=6, bg=True,
          weight="normal"):
    ax.text(x, y, s, ha=ha, va=va, fontsize=size, color=color, style=style, zorder=z, weight=weight,
            bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.9) if bg else None)


def save(fig, name):
    for ax in fig.axes:
        for t in ax.texts:
            t.set_fontsize(t.get_fontsize() * FS[0])
    fig.savefig(f"{OUT}/{name}.png", dpi=300)
    fig.savefig(f"{OUT}/{name}.pdf")
    plt.close(fig)


# =============================================================================================== Figure 2
def fig2():
    fig, ax = canvas(16, 7.2, 160, 72, fs=1.35)
    G, O, P, B = C["tool"][1], C["ledger"][1], C["prov"][1], C["people"][1]

    # --- stakeholders
    group(ax, 1.5, 30, 30, 40.5, "people", "Stakeholders (approvers)")
    for i, r in enumerate(["Compliance officer", "IT manager", "Infrastructure architect", "Software architect"]):
        box(ax, 3.5, 60.5 - i * 6, 26, 4.6, "people", r, tsize=8.5, fc="white")
    box(ax, 3.5, 31.5, 26, 8.6, "people", None,
        ["Ed25519 key pair per approver", "quorum: 2 distinct approvers incl.", "compliance role; no self-approval"],
        lsize=7.3, fc="white", dashed=True)
    group(ax, 1.5, 3, 30, 23.5, "people", "Engineers and AI agents")
    box(ax, 3.5, 5, 26, 15.5, "people", None,
        ["author blueprint changes in Git", "submit change requests", "read-only or sandbox access",
         "to the provisioning API", "cannot approve their own change"], lsize=7.5, fc="white")

    # --- inputs
    for x, t, ln in [(38, "Infrastructure blueprint", ["Terraform / OpenTofu (HCL)", "pinned provider versions", "no secrets in the blueprint"]),
                     (67, "Policy as code", ["OPA / conftest", "Rego rules TDGOV-001 to 009", "evaluated on the plan"]),
                     (96, "Secrets manager", ["HashiCorp Vault or environment", "injected only into the", "Terraform child process"])]:
        box(ax, x, 56.5, 26, 13, "ext", t, ln, tsize=8.8, lsize=7.2)

    # --- tdgov
    group(ax, 36, 28, 88, 22, "tool", "", lsize=9.5)
    ax.text(37.2, 29.0, "tdgov  (Python CLI)", ha="left", va="bottom", fontsize=9.5, weight="bold", color=G, zorder=3)
    cmds = [("validate", ["fmt, validate,", "plan, policy check"], [2]),
            ("submit", ["canonical bundle,", "change request"], [3, 6]),
            ("approve", ["Ed25519 signature", "over CR and digests"], [6]),
            ("deploy", ["approved bundle only;", "records state digest"], [7]),
            ("audit", ["integrity checks,", "then drift checks"], [4, 5])]
    cw, gap, x0 = 15.2, 1.7, 38.2
    cx = {}
    for i, (name, ln, steps) in enumerate(cmds):
        x = x0 + i * (cw + gap)
        box(ax, x, 32, cw, 13, "tool", f"tdgov {name}", ln, tsize=8.6, lsize=7.3, fc="white")
        for j, st in enumerate(reversed(steps)):
            badge(ax, x + cw - 2.0 - j * 3.6, 34.2, st, color=G)
        cx[name] = x + cw / 2

    # --- ledger
    group(ax, 36, 3, 88, 21.5, "ledger", "Blueprint repository: verifiable ledger  (immudb, or hash-chained file ledger)")
    chips = ["bundle +\nSHA-256", "change\nrequest", "signed\napprovals", "approved-\nbaseline ptr", "state\ndigest", "audit\nevents"]
    chw, chg, chx = 11.4, 2.3, 38.6
    for i, t in enumerate(chips):
        x = chx + i * (chw + chg)
        box(ax, x, 10, chw, 7.5, "ledger", None, fc="white")
        ax.text(x + chw / 2, 13.75, t, ha="center", va="center", fontsize=7.6, color=INK, zorder=5, linespacing=1.15)
        if i:
            arrow(ax, [(x - chg, 13.75), (x, 13.75)], color=O, lw=0.9)
    ax.text(74, 6.3, "each entry hash-linked to its predecessor; inclusion and consistency proofs",
            ha="center", va="center", fontsize=7.3, color="#5a3a10", style="italic", zorder=5)
    box(ax, 113.4, 4.2, 9.4, 4.8, "ledger", None, fc="#fff7ee", lw=0.9)
    ax.text(118.1, 6.6, "auditor's\ntrusted state", ha="center", va="center", fontsize=6.5, color=INK, zorder=5)
    ax.text(114.5, 20.8, "tampering with the\ndesired state (D5)", ha="center", va="center", fontsize=7, color=RED,
            weight="bold", zorder=6)
    arrow(ax, [(118, 18.6), (118, 17.6)], color=RED, lw=1.1, dashed=True)

    # --- provisioning
    group(ax, 129, 30, 29.5, 40.5, "prov", "Provisioning: Proxmox VE")
    for i, (n, br) in enumerate([("tdgov-lb", "vmbr0"), ("tdgov-app-1", "vmbr0 + vmbr1"),
                                 ("tdgov-app-2", "vmbr0 + vmbr1"), ("tdgov-db (PG 16)", "vmbr1 only")]):
        y = 61 - i * 6
        box(ax, 131, y, 25.5, 4.8, "prov", None, fc="white", lw=0.9)
        ax.text(132.2, y + 2.4, n, ha="left", va="center", fontsize=7.5, weight="bold", color=P, zorder=5)
        ax.text(155.4, y + 2.4, br, ha="right", va="center", fontsize=6.7, color="#555", zorder=5)
    box(ax, 131, 31, 25.5, 11.2, "prov", None,
        ["RBAC API tokens", "pipeline: sole writer; also refresh", "auditor: read-only (VM scan)", "engineers: read-only"],
        lsize=7.1, fc="white", dashed=True)
    group(ax, 129, 3, 29.5, 23.5, "ext", "Operations")
    box(ax, 131, 15, 25.5, 6.8, "ext", None, ["Scheduler", "cron / systemd timer"], lsize=7.5, fc="white")
    box(ax, 131, 5, 25.5, 8, "ext", None, ["Notifications", "e-mail / webhook to stakeholders"], lsize=7.3, fc="white")
    ax.text(153.5, 28.2, "out-of-band changes (drift D1–D4)", ha="right", va="center", fontsize=7, color=RED,
            weight="bold", zorder=6)
    arrow(ax, [(155.5, 26.6), (155.5, 30)], color=RED, lw=1.1, dashed=True)

    # --- flows
    arrow(ax, [(31.5, 13), (34.6, 13), (34.6, 63), (38, 63)], color=B)
    badge(ax, 34.6, 54, 1, color=B)
    arrow(ax, [(31.5, 48), (cx["approve"], 48), (cx["approve"], 45)], color=B, lw=1.2)
    label(ax, 62, 48, "signed approvals", size=7.2, color=B, weight="bold")
    arrow(ax, [(44, 56.5), (44, 45)])
    arrow(ax, [(72, 56.5), (72, 53.6), (49, 53.6), (49, 45)], lw=0.9)
    arrow(ax, [(80, 56.5), (80, 53.6), (93.5, 53.6), (93.5, 45)], lw=0.9)
    label(ax, 86.5, 53.6, "policy re-check", size=6.8)
    arrow(ax, [(109, 56.5), (109, 52.4), (98.5, 52.4), (98.5, 45)], lw=0.9, dashed=True)
    label(ax, 116.5, 54.4, "run-time injection", size=6.8, bg=False)
    arrow(ax, [(102, 45), (102, 51.5), (129, 51.5)], color=P, lw=1.3)
    badge(ax, 124, 51.5, 7, color=P)
    label(ax, 114, 51.5, "terraform apply", size=6.8, color=P)
    for name, lab in [("submit", "append"), ("approve", "append"), ("deploy", "read bundle,\nappend state"),
                      ("audit", "verify,\nappend")]:
        arrow(ax, [(cx[name], 32), (cx[name], 24.5)], color=O, both=True, lw=1.0)
        label(ax, cx[name], 28.3, lab, size=6.4, color=O)
    arrow(ax, [(121, 41), (131, 41)], color=P, lw=1.1, dashed=True)
    badge(ax, 125, 43.4, 4, color=P)
    label(ax, 126, 37.6, "refresh + scan", size=6.3, color=P, bg=False)
    arrow(ax, [(131, 18.4), (127.5, 18.4), (127.5, 37), (121, 37)], color="#606060", lw=0.9)
    label(ax, 127.5, 27, "trigger", size=6.4)
    arrow(ax, [(121, 34.5), (125, 34.5), (125, 9), (131, 9)], color="#606060", lw=0.9)
    arrow(ax, [(144, 5), (144, 1.3), (0.6, 1.3), (0.6, 52), (1.5, 52)], color=B, lw=1.0)
    badge(ax, 70, 1.3, 5, color=B)
    label(ax, 84, 1.3, "audit report (integrity and drift findings)", size=7, color=B)
    save(fig, "fig2_components")


# =============================================================================================== Figure 3
def fig3():
    fig, ax = canvas(10, 6.2, 100, 62, fs=1.4)
    P, G = C["prov"][1], C["tool"][1]
    group(ax, 1, 26, 98, 35, "prov", "Reference blueprint on one Proxmox VE node")
    box(ax, 3, 37, 14, 10, "ext", "DNS record", ["A record", "(RFC 2136)"], tsize=8.4, lsize=7.2, fc="white")
    box(ax, 21, 37, 14, 10, "prov", "Load balancer", ["tdgov-lb", "HAProxy"], tsize=8.2, lsize=7.2, fc="white")
    box(ax, 44, 45, 14, 8, "prov", "App server 1", ["tdgov-app-1"], tsize=8.2, lsize=7.2, fc="white")
    box(ax, 44, 31, 14, 8, "prov", "App server 2", ["tdgov-app-2"], tsize=8.2, lsize=7.2, fc="white")
    box(ax, 67, 35, 30, 13.5, "prov", "PostgreSQL 16", ["tdgov-db, port 6432", "(5432 rejected by policy)", "credentials from secrets manager"],
        tsize=8.4, lsize=7.2, fc="white")
    for bx, lab in [(39.5, "vmbr0\nfront end"), (62.5, "vmbr1\nprivate")]:
        ax.plot([bx, bx], [30.5, 54.2], color=P, lw=3.0, solid_capstyle="round", zorder=2)
        ax.text(bx, 54.9, lab, ha="center", va="bottom", fontsize=7, color=P, weight="bold", linespacing=1.05)
    arrow(ax, [(17, 42), (21, 42)], lw=1.0)
    for (x1, x2, y) in [(35, 39.5, 42), (39.5, 44, 49), (39.5, 44, 35), (58, 62.5, 49), (58, 62.5, 35), (62.5, 67, 41.5)]:
        ax.plot([x1, x2], [y, y], color=INK, lw=1.0, zorder=3)
    for (x, y) in [(39.5, 42), (39.5, 49), (39.5, 35), (62.5, 49), (62.5, 35), (62.5, 41.5)]:
        ax.add_patch(Circle((x, y), 0.5, fc=P, ec="white", lw=0.6, zorder=5))
    ax.add_patch(FancyBboxPatch((20, 26.9), 77, 2.9, boxstyle="round,pad=0,rounding_size=0.6",
                                fc="#efe6f4", ec=P, lw=0.8, ls=(0, (3, 2)), zorder=1))
    ax.text(58.5, 28.35, "all VM disks on the encrypted datastore", ha="center", va="center", fontsize=6.6,
            color=P, style="italic", zorder=3)

    box(ax, 1, 3.5, 20, 16, "ext", "Policy rules", ["DB on private bridge", "encrypted datastore", "non-default DB port",
                                                   "allowed PG version"], tsize=8.2, lsize=7.0)
    for x, t, ln, k in [(25, "tdgov validate", ["fmt, validate, plan", "conftest on the plan"], "tool"),
                        (51, "Approved baseline", ["signed approvals,", "recorded in the ledger"], "ledger"),
                        (77, "tdgov deploy", ["Terraform / OpenTofu", "bpg/proxmox provider"], "tool")]:
        box(ax, x, 6, 22, 11, k, t, ln, tsize=8.2, lsize=7.0)
    arrow(ax, [(21, 12), (25, 12)], lw=0.9, dashed=True, color="#606060")
    arrow(ax, [(47, 12), (51, 12)], lw=1.1)
    arrow(ax, [(73, 12), (77, 12)], lw=1.1)
    arrow(ax, [(36, 26), (36, 17)], lw=1.1)
    ax.text(37, 22.5, "blueprint", ha="left", va="center", fontsize=6.8, style="italic", color="#444")
    arrow(ax, [(88, 17), (88, 26)], lw=1.3, color=P)
    ax.text(89, 22.5, "apply", ha="left", va="center", fontsize=6.8, style="italic", color=P)
    save(fig, "fig3_blueprint")


# =============================================================================================== Figure 4
def fig4():
    fig, ax = canvas(16, 7.4, 160, 74, fs=1.35)
    O, P, G = C["ledger"][1], C["prov"][1], C["tool"][1]

    # Lane A
    group(ax, 1, 50, 158, 22.5, "tool", "A   Change path  (on request; framework steps 1–3, 6 and 7)")
    A = [("Blueprint change", ["HCL authored in Git", "by engineers or", "AI agents"], "ext"),
         ("Canonical bundle", ["deterministic archive", "SHA-256 digest", "per-file manifest"], "tool"),
         ("Validate", ["fmt, validate, plan", "conftest policies", "TDGOV-001 to 009"], "tool"),
         ("Change request", ["bundle digest", "base (predecessor)", "digest"], "tool"),
         ("Signed approvals", ["Ed25519 over CR,", "digest and base;", "quorum + roles"], "people"),
         ("Approved baseline", ["vN, pointer", "linked to vN−1"], "ledger"),
         ("Deploy", ["bundle from ledger,", "policy re-check,", "apply, record state"], "tool")]
    w, g, x0 = 18, 2.4, 3
    m = {}
    for i, (t, ln, k) in enumerate(A):
        x = x0 + i * (w + g)
        box(ax, x, 53.5, w, 12, k, t, ln, tsize=8.6, lsize=7.2, fc="white")
        m[i] = x + w / 2
        if i:
            arrow(ax, [(x - g, 59.5), (x, 59.5)], lw=1.1)
    for i, n in [(0, 1), (2, 2), (3, 3), (4, 6), (6, 7)]:
        badge(ax, m[i] - w / 2 + 0.2, 65.5, n, color=G)
    label(ax, m[2], 51.6, "violation: rejected", size=6.6, color=RED, bg=False)

    # Lane B
    group(ax, 1, 32, 158, 15, "ledger", "B   Ledger")
    ax.text(3, 38.25, "append-only, hash-chained;\nauditor keeps a trusted\nstate of verified entries", ha="left", va="center", fontsize=6.8, color="#5a3a10", style="italic", zorder=5)
    chips = [(m[1], "bundle"), (m[3], "change request"), (m[4], "approvals"), (m[5], "baseline vN"),
             (m[6], "state digest"), (151.5, "audit events")]
    cw = 13
    for i, (c, t) in enumerate(chips):
        ww = 12 if i == 5 else cw
        box(ax, c - ww / 2, 35, ww, 6.5, "ledger", None, fc="white")
        ax.text(c, 38.25, t, ha="center", va="center", fontsize=7.5, color=INK, zorder=5)
        if i < 5:
            arrow(ax, [(c, 53.5), (c, 41.5)], color=O, lw=0.9)
        if i:
            pc, pw = chips[i - 1][0], cw
            arrow(ax, [(pc + pw / 2, 38.25), (c - ww / 2, 38.25)], color=O, lw=0.8)

    # Lane C
    group(ax, 1, 1, 158, 28, "prov", "C   Scheduled audit  (cron / systemd timer; read-only; steps 4 and 5)")
    box(ax, 3, 7, 12, 12, "ext", "Trigger", ["fixed interval", "or on demand"], tsize=8.6, lsize=7.1, fc="white")
    box(ax, 19, 3, 36, 20.5, "ledger", "1  Is the desired state the approved one?",
        ["I1  ledger consistent with trusted state", "      (no rewrite, truncation or rollback)",
         "I2  baseline chain: versions, predecessors,", "      change requests (no replay or fork)",
         "I3  approvals: valid signatures, quorum,", "      required roles",
         "I4  IaC state digest = recorded digest"], tsize=8.4, lsize=7.0, fc="white", align="left")
    arrow(ax, [(15, 13), (19, 13)], lw=1.0)
    dx, dy, r = 63, 13, 4.5
    ax.add_patch(Polygon([(dx - r, dy), (dx, dy + r), (dx + r, dy), (dx, dy - r)], closed=True,
                         fc="white", ec=INK, lw=1.0, zorder=3))
    ax.text(dx, dy, "trusted?", ha="center", va="center", fontsize=7.5, weight="bold", zorder=4)
    arrow(ax, [(55, dy), (dx - r, dy)], lw=1.0)
    box(ax, 56.3, 18.8, 17.2, 6.6, "bad", None, fc=C["bad"][0])
    ax.text(64.9, 23.2, "TAMPERED (exit 4)", ha="center", va="center", fontsize=7.8, weight="bold", color=RED, zorder=5)
    ax.text(64.9, 20.6, "deployment blocked", ha="center", va="center", fontsize=6.7, color=INK, zorder=5)
    arrow(ax, [(dx, dy + r), (dx, 18.8)], color=RED, lw=1.0)
    ax.text(dx - 3.4, dy + r + 0.1, "no", fontsize=7, color=RED, weight="bold", zorder=6)
    arrow(ax, [(dx + r, dy), (74, dy)], lw=1.0)
    ax.text(dx + r + 1, dy + 0.8, "yes", fontsize=7, color=G, weight="bold", zorder=6)
    box(ax, 74, 2.5, 37, 19, "prov", "2  Does the deployment match it?",
        ["refresh-only plan: attribute drift (D1) and", "      deletion (D2), as read back by the provider",
         "plan: approved configuration vs. state",
         "API scan: unmanaged VMs in the blueprint's", "      identifier range (D3)",
         "in-guest drift (D4): not visible"], tsize=8.4, lsize=7.0, fc="white", align="left")
    box(ax, 115, 7, 22, 12, "ok", None, fc="white")
    ax.text(126, 16.3, "COMPLIANT / DRIFTED", ha="center", va="center", fontsize=7.7, weight="bold", color=G, zorder=5)
    ax.text(126, 12.6, "findings per drift class;", ha="center", va="center", fontsize=6.8, color=INK, zorder=5)
    ax.text(126, 10.2, "break-glass: \"expected\"", ha="center", va="center", fontsize=6.8, color=INK, zorder=5)
    arrow(ax, [(111, 13), (115, 13)], lw=1.0)
    box(ax, 141, 7, 16, 12, "ext", None, ["report to", "stakeholders", "(e-mail /", "webhook)"], lsize=6.9, fc="white")
    arrow(ax, [(137, 13), (141, 13)], lw=1.0)

    # links between lanes
    arrow(ax, [(37, 23.5), (37, 32)], color=O, lw=1.1, dashed=True)
    label(ax, 37, 30.3, "read + verify", size=6.6, color=O)
    arrow(ax, [(149, 19), (149, 35)], color=O, lw=1.1, dashed=True)
    label(ax, 149, 30.3, "append", size=6.6, color=O)
    arrow(ax, [(81, 20.5), (81, 22.5), (88, 22.5)], color=RED, lw=0.0, head=False)
    save(fig, "fig4_workflow")


def fig5():
    data = [("Infrastructure debt", 3, 0), ("Versioning debt", 3, 0), ("Environment debt", 3, 0),
            ("Documentation debt", 3, 0), ("Requirements debt", 2, 1), ("Architecture debt", 2, 1),
            ("Design debt", 2, 1), ("People debt", 2, 1), ("Test debt", 2, 1),
            ("Security debt", 1, 2), ("Maintenance debt", 1, 2)]
    tiers = ["Most\naddressed", "Partly\naddressed", "Least\naddressed"]
    BAR = "#2F5597"
    fig = plt.figure(figsize=(5.8, 3.5))  # inserted at this exact width, so text prints at its point size
    ax = fig.add_axes([0.255, 0.135, 0.585, 0.835])
    ys, y = [], 0.0
    for i, (_, v, t) in enumerate(data):
        if i and t != data[i - 1][2]:
            y += 0.6
        ys.append(y); y += 1.0
    for (name, v, t), yy in zip(data, ys):
        ax.barh(yy, v, height=0.62, color=BAR, zorder=3)
        ax.text(v + 0.12, yy, str(v), va="center", ha="left", fontsize=9, color=INK, zorder=4)
    ax.set_yticks(ys); ax.set_yticklabels([d[0] for d in data], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 8); ax.set_xticks(range(0, 9))
    ax.set_xlabel("Participants who considered the type addressed (of 8)", fontsize=9, labelpad=5)
    ax.tick_params(axis="x", labelsize=8.5, length=0, pad=3); ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#DDDDDD", lw=0.6, zorder=0)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#999999")
    for t, name in enumerate(tiers):
        tys = [yy for (_, _, tt), yy in zip(data, ys) if tt == t]
        lo, hi = min(tys) - 0.35, max(tys) + 0.35
        ax.plot([8.25, 8.4, 8.4, 8.25], [lo, lo, hi, hi], color="#777777", lw=0.8, clip_on=False)
        ax.text(8.55, (lo + hi) / 2, name, va="center", ha="left", fontsize=8.5, color="#444444", clip_on=False)
    fig.savefig(f"{OUT}/fig5_votes.png", dpi=600)
    fig.savefig(f"{OUT}/fig5_votes.pdf")
    plt.close(fig)


fig2(); fig3(); fig4(); fig5()
print("ok")
