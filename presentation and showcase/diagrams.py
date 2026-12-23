import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

from config import CHARTS_DIR, NAVY, TEAL, BLUE, CORAL, AMBER, TEXT_DARK, TEXT_MUTED, BORDER, CARD_BG

plt.rcParams["font.family"] = "DejaVu Sans"


def make_diagram_dual_witness():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.4), dpi=300, gridspec_kw={"width_ratios": [1.0, 1.15]})
    fig.subplots_adjust(wspace=0.14)

    # --- Left Panel: 3D Acoustic Geometry (ARGON) ---
    ax1.set_xlim(0, 10)
    ax1.set_ylim(0, 8.2)
    ax1.axis("off")
    box1 = patches.FancyBboxPatch((0.15, 0.15), 9.7, 7.9, boxstyle="round,pad=0.1,rounding_size=0.25",
                                  facecolor=CARD_BG, edgecolor=BORDER, linewidth=1.2)
    ax1.add_patch(box1)
    ax1.text(5.0, 7.65, "Witness 1: 3D Acoustic Geometry (ARGON)", ha="center", va="center",
             fontsize=10.5, fontweight="bold", color=NAVY)

    # Wearer head/chin & torso schematic
    head = patches.Ellipse((3.2, 6.1), 2.1, 1.7, facecolor="#E2E8F0", edgecolor=NAVY, linewidth=1.5)
    ax1.add_patch(head)
    ax1.text(3.2, 6.25, "Wearer\nMouth", ha="center", va="center", fontsize=8.5, fontweight="bold", color=NAVY)
    # Chin shadow zone
    chin_arc = patches.FancyBboxPatch((2.05, 4.98), 2.30, 0.36, boxstyle="round,pad=0.02,rounding_size=0.1",
                                      facecolor="#DBEAFE", edgecolor=BLUE, linewidth=1.0)
    ax1.add_patch(chin_arc)
    ax1.text(3.2, 5.16, "Chin Shadow (9-14 kHz)", ha="center", va="center", fontsize=6.6, fontweight="bold", color=BLUE)

    # Torso line
    ax1.plot([1.85, 1.85], [1.1, 4.9], color="#94A3B8", lw=3)
    ax1.text(0.95, 3.0, "Sternum /\nChest\nBounce\n(~17 cm)", ha="center", va="center", fontsize=7.2, fontweight="bold", color=AMBER)

    # Pendant box
    pend = patches.FancyBboxPatch((2.5, 1.4), 1.4, 1.5, boxstyle="round,pad=0.05,rounding_size=0.12",
                                  facecolor="#FFFFFF", edgecolor=TEAL, linewidth=2)
    ax1.add_patch(pend)
    ax1.plot(3.2, 2.65, "o", color=TEAL, markersize=6)
    ax1.plot(2.8, 1.75, "o", color=BLUE, markersize=6)
    ax1.plot([2.8, 3.2], [1.75, 2.65], "--", color=NAVY, lw=1.2)
    ax1.text(3.48, 2.68, "Top (0,+29)", fontsize=6.8, fontweight="bold", color=TEAL)
    ax1.text(3.05, 1.70, "Front (-15,0)", fontsize=6.8, fontweight="bold", color=BLUE)

    # Direct path arrow
    ax1.annotate("", xy=(3.2, 2.95), xytext=(3.2, 4.92),
                 arrowprops=dict(arrowstyle="->", color=TEAL, lw=2.0))
    ax1.text(4.65, 4.15, "28–34 cm\nDirect Path", fontsize=7.6, fontweight="bold", color=TEAL, ha="center")

    # Chest reflection arrow
    ax1.annotate("", xy=(2.75, 2.0), xytext=(1.90, 3.8),
                 arrowprops=dict(arrowstyle="->", color=AMBER, lw=1.5, ls="--"))
    ax1.text(4.95, 3.25, "800–1200 Hz\nComb Notch", fontsize=7.3, fontweight="bold", color=AMBER, ha="center")

    # Geometry stats box on right side of left panel
    stats = (
        "3D-Printed Baseline:\n"
        "• d = 32.6 mm, 27.3° right tilt\n"
        "• Max direct delay = 95.2 µs\n"
        "• Custom PCB fixes blind spot:\n"
        "  DX=0, DY=44 mm"
    )
    ax1.text(5.7, 5.4, stats, fontsize=7.8, color=TEXT_DARK, va="top",
             bbox=dict(boxstyle="round,pad=0.35", facecolor="#FFFFFF", edgecolor=BORDER, lw=1))

    # --- Right Panel: ShipV2 Joint Fusion ---
    ax2.set_xlim(0, 10.5)
    ax2.set_ylim(0, 8.2)
    ax2.axis("off")
    box2 = patches.FancyBboxPatch((0.1, 0.15), 10.3, 7.9, boxstyle="round,pad=0.1,rounding_size=0.25",
                                  facecolor=CARD_BG, edgecolor=BORDER, linewidth=1.2)
    ax2.add_patch(box2)
    ax2.text(5.25, 7.65, "Witness 2 & ShipV2 Joint Cluster Fusion", ha="center", va="center",
             fontsize=10.5, fontweight="bold", color=NAVY)

    # Top two witness boxes
    w1 = patches.FancyBboxPatch((0.45, 5.25), 4.5, 1.85, boxstyle="round,pad=0.06,rounding_size=0.15",
                                facecolor="#F0FDFA", edgecolor=TEAL, linewidth=1.5)
    w2 = patches.FancyBboxPatch((5.55, 5.25), 4.5, 1.85, boxstyle="round,pad=0.06,rounding_size=0.15",
                                facecolor="#EFF6FF", edgecolor=BLUE, linewidth=1.5)
    ax2.add_patch(w1)
    ax2.add_patch(w2)
    ax2.text(2.7, 6.72, "ARGON Blended (Spatial)", ha="center", fontsize=8.8, fontweight="bold", color=TEAL)
    ax2.text(2.7, 6.02, "m = 0.5·m_0ms + 0.5·m_150ms\n→ cluster_spatial_share", ha="center", va="center", fontsize=7.8, color=TEXT_DARK)

    ax2.text(7.8, 6.72, "ECAPA-TDNN (Biometric)", ha="center", fontsize=8.8, fontweight="bold", color=BLUE)
    ax2.text(7.8, 6.02, "192-dim, 0.10 RMS norm\n+0.31 margin (+0.666 vs +0.357)", ha="center", va="center", fontsize=7.6, color=TEXT_DARK)

    # Arrows down to fusion box
    ax2.annotate("", xy=(3.8, 4.55), xytext=(2.7, 5.2), arrowprops=dict(arrowstyle="->", color=TEAL, lw=1.8))
    ax2.annotate("", xy=(6.7, 4.55), xytext=(7.8, 5.2), arrowprops=dict(arrowstyle="->", color=BLUE, lw=1.8))

    # Fusion Formula Box
    fuse = patches.FancyBboxPatch((0.45, 3.05), 9.6, 1.45, boxstyle="round,pad=0.06,rounding_size=0.15",
                                  facecolor="#1B365D", edgecolor=NAVY, linewidth=1.5)
    ax2.add_patch(fuse)
    ax2.text(5.25, 4.08, "Joint Cluster Wearer Score", ha="center", fontsize=9.2, fontweight="bold", color="#99F6E4")
    ax2.text(5.25, 3.48, "Score = 0.70 × ECAPA_top_sim  +  0.30 × cluster_spatial_share", ha="center", fontsize=7.8, fontweight="bold", color="#FFFFFF")

    # Arrow to gates
    ax2.annotate("", xy=(5.25, 2.45), xytext=(5.25, 3.02), arrowprops=dict(arrowstyle="->", color=NAVY, lw=1.8))

    # Gate Box
    gate = patches.FancyBboxPatch((0.45, 0.55), 9.6, 1.85, boxstyle="round,pad=0.06,rounding_size=0.15",
                                  facecolor="#FFFFFF", edgecolor=TEAL, linewidth=1.4)
    ax2.add_patch(gate)
    ax2.text(5.25, 2.02, "SingleWearer_Cluster + Split-Merge Decision Gate", ha="center", fontsize=8.6, fontweight="bold", color=NAVY)
    ax2.text(5.25, 1.25, "• Primary wearer cluster enforced (100% across 34 recordings)\n"
                        "• Split-merge: top_sim ≥ 0.55, within 0.05 of max, spatial_share ≥ 0.45\n"
                        "• Short turns (< 2.5 s) or unenrolled → spatial_line_fallback",
             ha="center", va="center", fontsize=7.6, color=TEXT_DARK)

    out = os.path.join(CHARTS_DIR, "diagram_dual_witness.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.06, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_diagram_dfd_architecture():
    fig, ax = plt.subplots(figsize=(11.5, 4.6), dpi=300)
    ax.set_xlim(0, 15.2)
    ax.set_ylim(0, 6.0)
    ax.axis("off")

    stages = [
        (0.2, 2.8, NAVY, "#EFF6FF", "1. Edge Pendant",
         "ESP32-S3 N8R2\n2× INMP441 I2S\n\n• 48 kHz Stereo\n• 60s WAV (11.52 MB)\n• 0 B dropped\n• Wi-Fi TCP_NODELAY"),
        (3.25, 2.8, BLUE, "#F0F9FF", "2. Android Relay",
         "ShipV1/android_app\n(~51 KB APK, :8080)\n\n• GET /hello sync\n• POST /upload\n• pending_chunks/\n• 1-tap Review UI"),
        (6.3, 2.8, TEAL, "#F0FDFA", "3. Ingest & STT",
         "Cloudflare -> :8765\nShipV2/main.py serve\n\n• Silero VAD (0.0 floor)\n• 94% quiet savings\n• Vertex 3.8-flash\n• Sleep-day Hinglish"),
        (9.35, 2.8, TEAL, "#ECFDF5", "4. Dual-Witness",
         "ARGON + ECAPA\nShipV2 Attribution\n\n• 80 Hz–14 kHz ILD/TDoA\n• 192-dim 0.10 RMS\n• SingleWearer Merge\n• 90.0% Decided Acc"),
        (12.4, 2.8, NAVY, "#F8FAFC", "5. Memory & MCP",
         "signals.py + SQLite\nShipV2/main.py mcp\n\n• Trust Gate (no guess)\n• SQLite + FTS5\n• Provenance spans\n• AI Client Recall"),
    ]

    for i, (x0, w, ec, fc, title, body) in enumerate(stages):
        card = patches.FancyBboxPatch((x0, 0.7), w, 4.7, boxstyle="round,pad=0.06,rounding_size=0.2",
                                      facecolor=fc, edgecolor=ec, linewidth=2.0)
        ax.add_patch(card)
        hdr = patches.FancyBboxPatch((x0, 4.55), w, 0.85, boxstyle="round,pad=0.04,rounding_size=0.18",
                                     facecolor=ec, edgecolor="none")
        ax.add_patch(hdr)
        ax.text(x0 + w / 2, 4.97, title, ha="center", va="center", color="#FFFFFF", fontsize=9.2, fontweight="bold")
        ax.text(x0 + w / 2, 2.55, body, ha="center", va="center", color=TEXT_DARK, fontsize=7.6, linespacing=1.35)

        if i < len(stages) - 1:
            ax.annotate("", xy=(x0 + w + 0.23, 3.05), xytext=(x0 + w + 0.02, 3.05),
                        arrowprops=dict(arrowstyle="->", color=NAVY, lw=2.2))

    ax.text(7.6, 0.22, "End-to-End Local-First Data Flow: Lossless Edge Capture -> Phone Queue -> Dual-Witness Server -> Provenance MCP Memory",
            ha="center", va="center", fontsize=8.5, fontweight="bold", color=TEXT_MUTED)

    out = os.path.join(CHARTS_DIR, "diagram_dfd_architecture.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.06, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_diagram_db_schema():
    fig, ax = plt.subplots(figsize=(7.0, 5.6), dpi=300)
    ax.set_xlim(0, 11.0)
    ax.set_ylim(0, 8.8)
    ax.axis("off")

    def draw_table(x, y, w, h, title, cols, hdr_col=NAVY):
        box = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.04,rounding_size=0.15",
                                     facecolor="#FFFFFF", edgecolor=hdr_col, linewidth=1.6)
        ax.add_patch(box)
        hdr = patches.FancyBboxPatch((x, y + h - 0.65), w, 0.65, boxstyle="round,pad=0.02,rounding_size=0.12",
                                     facecolor=hdr_col, edgecolor="none")
        ax.add_patch(hdr)
        ax.text(x + w / 2, y + h - 0.32, title, ha="center", va="center", color="#FFFFFF", fontsize=9.5, fontweight="bold")
        cy = y + h - 1.05
        for col_name, col_type in cols:
            ax.text(x + 0.2, cy, col_name, ha="left", va="center", color=TEXT_DARK, fontsize=8.0, fontweight="bold")
            ax.text(x + w - 0.2, cy, col_type, ha="right", va="center", color=TEXT_MUTED, fontsize=7.5)
            cy -= 0.42

    draw_table(0.3, 4.7, 4.7, 3.7, "recordings", [
        ("id (PK)", "TEXT"),
        ("device_ts", "INTEGER"),
        ("wall_clock_utc", "INTEGER"),
        ("sleep_day", "TEXT"),
        ("duration_s", "REAL"),
        ("wav_path", "TEXT"),
        ("status", "TEXT"),
    ], NAVY)

    draw_table(6.0, 4.3, 4.7, 4.1, "turns", [
        ("id (PK)", "TEXT"),
        ("recording_id (FK)", "TEXT"),
        ("speaker_raw", "TEXT"),
        ("owner_label", "TEXT"),
        ("argon_margin", "REAL"),
        ("ecapa_sim", "REAL"),
        ("confidence", "REAL"),
        ("transcript_utf8", "TEXT"),
    ], TEAL)

    draw_table(0.3, 0.25, 4.7, 3.45, "signals", [
        ("id (PK)", "TEXT"),
        ("turn_id (FK)", "TEXT"),
        ("signal_type", "task|mem|fup|rev"),
        ("trust_state", "TEXT"),
        ("lifecycle", "pend|done|sup"),
        ("content", "TEXT"),
    ], BLUE)

    draw_table(6.0, 0.6, 4.7, 2.6, "memory_fts5 (Virtual)", [
        ("turn_id / signal_id", "UNINDEXED"),
        ("transcript_utf8", "FTS5 TOKEN"),
        ("content", "FTS5 TOKEN"),
        ("Query Latency", "Sub-ms Recall"),
    ], AMBER)

    # Connectors
    # recordings -> turns (1:N)
    ax.annotate("", xy=(5.95, 6.55), xytext=(5.05, 6.55), arrowprops=dict(arrowstyle="->", color=NAVY, lw=2.0))
    ax.text(5.5, 6.82, "1 : N", ha="center", fontsize=8.5, fontweight="bold", color=NAVY)

    # turns -> signals (1:N)
    ax.annotate("", xy=(5.05, 2.2), xytext=(6.0, 4.5),
                arrowprops=dict(arrowstyle="->", color=BLUE, lw=1.8, connectionstyle="arc3,rad=0.15"))
    ax.text(5.35, 3.65, "1 : N", ha="center", fontsize=8.5, fontweight="bold", color=BLUE)

    # turns & signals -> FTS5
    ax.annotate("", xy=(8.35, 3.25), xytext=(8.35, 4.25), arrowprops=dict(arrowstyle="->", color=AMBER, lw=1.8, ls="--"))
    ax.text(9.35, 3.75, "FTS5 Index", ha="center", fontsize=7.8, fontweight="bold", color=AMBER)

    ax.annotate("", xy=(5.95, 1.8), xytext=(5.05, 1.8), arrowprops=dict(arrowstyle="->", color=AMBER, lw=1.8, ls="--"))

    out = os.path.join(CHARTS_DIR, "diagram_db_schema.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.06, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


if __name__ == "__main__":
    make_diagram_dual_witness()
    make_diagram_dfd_architecture()
    make_diagram_db_schema()
