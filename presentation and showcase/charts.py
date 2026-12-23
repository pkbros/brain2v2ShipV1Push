import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

from config import (
    CHARTS_DIR, NAVY, TEAL, BLUE, CORAL, CORAL_LIGHT, AMBER,
    TEXT_DARK, TEXT_MUTED, SLATE_LIGHT, BORDER, CARD_BG
)

plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.edgecolor"] = BORDER
plt.rcParams["axes.linewidth"] = 0.8


def _style_ax(ax, grid_axis="x"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis=grid_axis, linestyle="--", alpha=0.35, color="#CBD5E1", zorder=0)
    ax.set_axisbelow(True)


def make_chart_killed_hypotheses():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.8, 5.2), dpi=300, gridspec_kw={"width_ratios": [1.15, 1.0]})
    fig.subplots_adjust(wspace=0.48)

    # Left panel: Motion/Rub Artifact Multiplier vs Speech Signal
    labels = [
        "Single Chest Mic\n(RMS Ratio)",
        "Piezo Contact Disc\n(Broadband)",
        "MPU6500\n(Collarbone)",
    ]
    y = np.arange(len(labels))
    h = 0.34
    speech_vals = [1.0, 1.2, 2.0]  # Chest mic normalized: Owner 0.204 vs Other 0.214 (+1.4dB partner, +3.1dB rub)
    noise_vals = [2.04, 4.9, 10.0]  # Shirt rub +3.1 dB (~2.04x power/amp), Piezo 4.9x, MPU 10.0x

    ax1.barh(y + h / 2, speech_vals, height=h, color=BLUE, label="Owner Speech Signal", zorder=3)
    ax1.barh(y - h / 2, noise_vals, height=h, color=CORAL, label="Motion / Rub / Partner", zorder=3)

    speech_notes = ["0.204 RMS (vs 0.214 Other)", "1.2x (1.0-1.35x)", "2.0x (1.5-2.5x)"]
    noise_notes = ["+3.1 dB rub / +1.4 dB partner", "4.9x (3.9-5.9x) KILLED", "10.0x (5-15x) KILLED"]
    for i in range(len(labels)):
        ax1.text(speech_vals[i] + 0.25, y[i] + h / 2, speech_notes[i], va="center", fontsize=8.2, color=TEXT_DARK, fontweight="bold")
        ax1.text(noise_vals[i] + 0.25, y[i] - h / 2, noise_notes[i], va="center", fontsize=8.2, color=CORAL, fontweight="bold")

    ax1.set_yticks(y)
    ax1.set_yticklabels(labels, fontsize=9, fontweight="bold", color=TEXT_DARK)
    ax1.set_xlim(0, 17.5)
    ax1.set_ylim(-0.6, 2.95)
    ax1.set_xlabel("Signal-to-Floor Multiplier / Relative Level", fontsize=9, color=TEXT_MUTED)
    ax1.set_title("Hardware Contact & Loudness Kills", fontsize=11, fontweight="bold", color=NAVY, pad=10)
    ax1.legend(loc="upper right", frameon=True, facecolor="#FFFFFF", edgecolor=BORDER, fontsize=8)
    _style_ax(ax1, "x")

    # Right panel: Early Baseline Failure Rates / Scores
    r_labels = [
        "Jaw-Band\nCorr (r)",
        "TSE-Pos-Neg\nRecall (SOL)",
        "LLM Text\nArbiter",
        "Resemblyzer\nConfound",
    ]
    r_vals = [8.0, 45.7, 61.0, 33.3]  # r=0.08 (8%), 45.7%, 61.0%, 33.3% false-owner
    r_notes = [
        "r = 0.08 (+0.07-0.09)",
        "45.7% Recall (Failed)",
        "61.0% (53-69%, Killed)",
        "33.3% False-Owner\n(Friend 0.817 > Own 0.791)",
    ]
    r_cols = [CORAL, AMBER, CORAL, CORAL]
    y2 = np.arange(len(r_labels))
    ax2.barh(y2, r_vals, height=0.52, color=r_cols, zorder=3)
    for i, v in enumerate(r_vals):
        ax2.text(v + 1.8, y2[i], r_notes[i], va="center", fontsize=8.2, color=TEXT_DARK, fontweight="bold")

    ax2.set_yticks(y2)
    ax2.set_yticklabels(r_labels, fontsize=9, fontweight="bold", color=TEXT_DARK)
    ax2.set_xlim(0, 108)
    ax2.set_xlabel("Score / Error Metric (%)", fontsize=9, color=TEXT_MUTED)
    ax2.set_title("Early Software & ML Baselines", fontsize=11, fontweight="bold", color=NAVY, pad=10)
    _style_ax(ax2, "x")

    out = os.path.join(CHARTS_DIR, "chart_killed_hypotheses.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.08, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_chart_campus_benchmark():
    fig, ax = plt.subplots(figsize=(6.4, 4.9), dpi=300)
    systems = [
        "ARGON\nOnly",
        "1-Mic\nPer-Line",
        "ShipV1",
        "1-Mic\nCluster",
        "ShipV2\nOverall",
        "ShipV2\nDecided",
    ]
    vals = [52.9, 59.2, 61.6, 68.1, 88.0, 90.0]
    cols = [TEXT_MUTED, CORAL, SLATE_LIGHT, CORAL_LIGHT, TEAL, NAVY]

    x = np.arange(len(systems))
    bars = ax.bar(x, vals, width=0.58, color=cols, zorder=3)

    for i, (b, v) in enumerate(zip(bars, vals)):
        if i >= 4:
            ax.text(b.get_x() + b.get_width() / 2, v - 4.0, f"{v:.1f}%", ha="center", va="top",
                    fontsize=10, fontweight="bold", color="#FFFFFF")
        else:
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", va="bottom",
                    fontsize=10, fontweight="bold", color=TEXT_DARK)

    # Ceiling line
    ax.axhline(91.4, color=AMBER, linestyle="--", linewidth=1.8, zorder=4)
    ax.text(-0.35, 93.8, "Gemini Cluster-Purity Ceiling: 91.4% (Within 1.4% of ceiling)",
            color=AMBER, fontsize=8.8, fontweight="bold")

    # Callout for +19.9% vs 1-Mic Cluster
    ax.annotate("+19.9% vs\n1-Mic Cluster", xy=(4, 88.0), xytext=(2.5, 81.5),
                arrowprops=dict(arrowstyle="->", color=TEAL, lw=1.5),
                fontsize=8.5, fontweight="bold", color=TEAL, ha="center",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="#F0FDFA", edgecolor=TEAL, lw=1))

    ax.set_xticks(x)
    ax.set_xticklabels(systems, fontsize=9, fontweight="bold", color=TEXT_DARK)
    ax.set_ylim(0, 103)
    ax.set_ylabel("Attribution Accuracy (%)", fontsize=10, fontweight="bold", color=TEXT_DARK)
    ax.set_title("573-Line Campus Benchmark (34 Recordings, 23 Wearers)", fontsize=11, fontweight="bold", color=NAVY, pad=10)
    _style_ax(ax, "y")

    out = os.path.join(CHARTS_DIR, "chart_campus_benchmark.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.08, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_chart_shipv2_head_to_head():
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(5.2, 4.9), dpi=300, gridspec_kw={"height_ratios": [1.0, 1.65]})
    fig.subplots_adjust(hspace=0.52)

    # Top: Stacked horizontal bar (17W / 2T / 0L)
    ax1.barh([0], [17], height=0.5, color=TEAL, label="Wins (17)")
    ax1.barh([0], [2], left=[17], height=0.5, color=SLATE_LIGHT, label="Ties (2)")
    ax1.text(8.5, 0, "17 Wins (89.5%)", ha="center", va="center", color="#FFFFFF", fontsize=9.5, fontweight="bold")
    ax1.text(18.0, 0, "2 Ties", ha="center", va="center", color=TEXT_DARK, fontsize=8.2, fontweight="bold")
    ax1.set_xlim(0, 19.5)
    ax1.set_ylim(-0.6, 0.7)
    ax1.set_yticks([])
    ax1.set_xticks([0, 5, 10, 15, 19])
    ax1.set_title("Head-to-Head vs. ShipV1 (19 Labeled Subjects, 0 Losses)", fontsize=10, fontweight="bold", color=NAVY, pad=6)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.spines["left"].set_visible(False)

    # Bottom: 3 horizontal impact bars
    m_labels = [
        "Primary Wearer ID\n(34/34 Recordings)",
        "LLM & DB Cost\nReduction",
        "Abstained Turns\nCut (8/573 left)",
    ]
    m_vals = [100.0, 50.0, 93.7]
    m_texts = ["100.0% (27/27 Batch 2)", "-50.0% (Single Blended Arm)", "-93.7% (98.6% Coverage)"]
    m_cols = [NAVY, BLUE, TEAL]
    y = np.arange(len(m_labels))
    ax2.barh(y, m_vals, height=0.52, color=m_cols, zorder=3)
    for i, (v, t) in enumerate(zip(m_vals, m_texts)):
        ax2.text(min(v, 95) - 3 if v > 80 else v + 2.5, y[i], t,
                 va="center", ha="right" if v > 80 else "left",
                 color="#FFFFFF" if v > 80 else TEXT_DARK, fontsize=8.3, fontweight="bold")
    ax2.set_yticks(y)
    ax2.set_yticklabels(m_labels, fontsize=8.8, fontweight="bold", color=TEXT_DARK)
    ax2.set_xlim(0, 105)
    ax2.set_xlabel("Impact (%)", fontsize=9, color=TEXT_MUTED)
    ax2.set_title("ShipV2 Operational & Coverage Gains", fontsize=10, fontweight="bold", color=NAVY, pad=8)
    _style_ax(ax2, "x")

    out = os.path.join(CHARTS_DIR, "chart_shipv2_head_to_head.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.08, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_chart_argon_frequency_auc():
    fig, ax = plt.subplots(figsize=(5.5, 4.3), dpi=300)
    bands = [
        "500–800 Hz\nConstructive",
        "800–1200 Hz\nChest Notch",
        "1.2–3 kHz\nConstructive",
        "9–14 kHz\nChin Shadow",
        "0.25–2.5 kHz\nHarmonic",
    ]
    aucs = [0.892, 0.724, 0.876, 0.890, 0.903]
    cols = [TEAL, AMBER, TEAL, BLUE, NAVY]

    x = np.arange(len(bands))
    bars = ax.bar(x, aucs, width=0.55, color=cols, zorder=3)
    for b, v in zip(bars, aucs):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.008, f"{v:.3f}", ha="center", va="bottom",
                fontsize=9.5, fontweight="bold", color=TEXT_DARK)

    ax.annotate("~17 cm sternum\ncomb notch", xy=(1, 0.724), xytext=(1, 0.61),
                arrowprops=dict(arrowstyle="->", color=AMBER, lw=1.4),
                ha="center", fontsize=8, fontweight="bold", color=AMBER,
                bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFFBEB", edgecolor=AMBER, lw=0.8))

    ax.annotate("0.955 vs laptop", xy=(4, 0.903), xytext=(3.65, 0.965),
                arrowprops=dict(arrowstyle="->", color=NAVY, lw=1.4),
                ha="center", fontsize=8, fontweight="bold", color=NAVY,
                bbox=dict(boxstyle="round,pad=0.2", facecolor="#EFF6FF", edgecolor=NAVY, lw=0.8))

    ax.set_xticks(x)
    ax.set_xticklabels(bands, fontsize=7.8, fontweight="bold", color=TEXT_DARK)
    ax.set_ylim(0.50, 1.02)
    ax.set_ylabel("Pooled Frame-Level AUC (5,500 frames)", fontsize=9.5, fontweight="bold", color=TEXT_DARK)
    ax.set_title("ARGON Full-Bandwidth Physical Cues (80 Hz–14 kHz)", fontsize=10.5, fontweight="bold", color=NAVY, pad=10)
    _style_ax(ax, "y")

    out = os.path.join(CHARTS_DIR, "chart_argon_frequency_auc.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.08, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


def make_chart_bilateral_fpr():
    fig, ax = plt.subplots(figsize=(5.3, 4.3), dpi=300)
    groups = ["Boxcar\nAveraging", "ARGON 0ms\nBilateral", "ARGON 150ms\nAnchored"]
    x = np.arange(len(groups))
    w = 0.34

    fpr = [43.1, 4.5, 3.8]
    recall = [0.0, 92.7, 93.9]  # Boxcar boundary smear failure (N/A)

    b1 = ax.bar(x - w / 2, fpr, width=w, color=[CORAL, TEAL, TEAL], label="Boundary / Pooled FPR (%) ↓", zorder=3)
    b2 = ax.bar(x[1:] + w / 2, recall[1:], width=w, color=NAVY, label="Pooled Recall (%) ↑", zorder=3)

    ax.text(x[0] - w / 2, 43.1 + 1.8, "43.1%\n(Smear)", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=CORAL)
    ax.text(x[0] + w / 2, 3.0, "N/A\n(Failed)", ha="center", va="bottom", fontsize=8, fontweight="bold", color=TEXT_MUTED)

    for idx in [1, 2]:
        ax.text(x[idx] - w / 2, fpr[idx] + 1.8, f"{fpr[idx]:.1f}%", ha="center", va="bottom", fontsize=9, fontweight="bold", color=TEAL)
        ax.text(x[idx] + w / 2, recall[idx] + 1.8, f"{recall[idx]:.1f}%", ha="center", va="bottom", fontsize=9, fontweight="bold", color=NAVY)

    ax.text(1.45, 72.0, "0 / 652 absent-owner FPs\non -5 / 0 / +5 dB mixtures",
            ha="center", va="center", fontsize=8.5, fontweight="bold", color=TEAL,
            bbox=dict(boxstyle="round,pad=0.35", facecolor="#F0FDFA", edgecolor=TEAL, lw=1.2))

    ax.set_xticks(x)
    ax.set_xticklabels(groups, fontsize=9, fontweight="bold", color=TEXT_DARK)
    ax.set_ylim(0, 108)
    ax.set_ylabel("Percentage (%)", fontsize=9.5, fontweight="bold", color=TEXT_DARK)
    ax.set_title("Edge-Stopping Bilateral Filter vs. Boxcar", fontsize=10.5, fontweight="bold", color=NAVY, pad=10)
    ax.legend(loc="upper left", frameon=True, facecolor="#FFFFFF", edgecolor=BORDER, fontsize=8)
    _style_ax(ax, "y")

    out = os.path.join(CHARTS_DIR, "chart_bilateral_fpr.png")
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.08, transparent=True)
    plt.close(fig)
    print(f"Saved {out}")


if __name__ == "__main__":
    make_chart_killed_hypotheses()
    make_chart_campus_benchmark()
    make_chart_shipv2_head_to_head()
    make_chart_argon_frequency_auc()
    make_chart_bilateral_fpr()
