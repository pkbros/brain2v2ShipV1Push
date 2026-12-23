import os
import pymupdf  # PyMuPDF
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")


def extract_rkgit_header():
    pdf_path = os.path.join(ASSETS_DIR, "template.pdf")
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"Missing template PDF at {pdf_path}")
    doc = pymupdf.open(pdf_path)
    page = doc[0]
    pix = page.get_pixmap(dpi=300)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    w, h = img.size
    # Crop top institutional banner (0% to 19.5% height, trim outer 2% margins)
    crop = img.crop((int(w * 0.02), int(h * 0.01), int(w * 0.98), int(h * 0.195)))
    out_path = os.path.join(ASSETS_DIR, "rkit_header.png")
    crop.save(out_path, "PNG")
    doc.close()
    print(f"Saved {out_path} ({crop.size})")


def make_android_mockup():
    fig, ax = plt.subplots(figsize=(6.8, 7.0), dpi=300)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10.4)
    ax.axis("off")

    # Phone outer shell
    shell = patches.FancyBboxPatch((0.8, 0.28), 8.4, 9.85, boxstyle="round,pad=0.12,rounding_size=0.4",
                                   facecolor="#0F172A", edgecolor="#334155", linewidth=2.5)
    ax.add_patch(shell)
    screen = patches.FancyBboxPatch((1.05, 0.52), 7.9, 9.35, boxstyle="round,pad=0.04,rounding_size=0.22",
                                    facecolor="#F8FAFC", edgecolor="none")
    ax.add_patch(screen)

    # Top App Bar
    topbar = patches.FancyBboxPatch((1.05, 8.85), 7.9, 1.02, boxstyle="round,pad=0.0,rounding_size=0.18",
                                    facecolor="#1B365D", edgecolor="none")
    ax.add_patch(topbar)
    ax.text(1.35, 9.48, "Brain2 Relay", color="#FFFFFF", fontsize=11.5, fontweight="bold", family="DejaVu Sans")
    ax.text(1.35, 9.06, "LISTENING on 192.168.43.1:8080  |  Tunnel: OK", color="#99F6E4", fontsize=7.5, family="DejaVu Sans")

    # Mode Tabs (Normal | Research)
    tab_n = patches.FancyBboxPatch((1.3, 8.15), 3.55, 0.52, boxstyle="round,pad=0.04,rounding_size=0.12",
                                   facecolor="#FFFFFF", edgecolor="#CBD5E1", linewidth=1)
    tab_r = patches.FancyBboxPatch((5.15, 8.15), 3.55, 0.52, boxstyle="round,pad=0.04,rounding_size=0.12",
                                   facecolor="#0D9488", edgecolor="#0D9488", linewidth=1)
    ax.add_patch(tab_n)
    ax.add_patch(tab_r)
    ax.text(3.07, 8.41, "Normal Mode", ha="center", va="center", color="#475569", fontsize=8.5, fontweight="bold")
    ax.text(6.92, 8.41, "Research Mode", ha="center", va="center", color="#FFFFFF", fontsize=8.5, fontweight="bold")

    # Status Card
    card1 = patches.FancyBboxPatch((1.3, 6.42), 7.4, 1.52, boxstyle="round,pad=0.05,rounding_size=0.14",
                                   facecolor="#FFFFFF", edgecolor="#E2E8F0", linewidth=1.2)
    ax.add_patch(card1)
    ax.text(1.5, 7.66, "Pendant: CONNECTED   •   Queue: 0 pending", color="#0D9488", fontsize=8.0, fontweight="bold")
    ax.text(1.5, 7.26, "Last: REC_00042_1796292129037_sub_00035.wav", color="#1E293B", fontsize=7.2)
    ax.text(1.5, 6.90, "Integrity: 11,520,044 B (0 B drop) • HTTP 200", color="#475569", fontsize=7.2)
    btn_pause = patches.FancyBboxPatch((1.5, 6.50), 3.35, 0.30, boxstyle="round,pad=0.02,rounding_size=0.08",
                                       facecolor="#FEF2F2", edgecolor="#FCA5A5", linewidth=0.8)
    btn_enroll = patches.FancyBboxPatch((5.1, 6.50), 3.35, 0.30, boxstyle="round,pad=0.02,rounding_size=0.08",
                                        facecolor="#EFF6FF", edgecolor="#93C5FD", linewidth=0.8)
    ax.add_patch(btn_pause)
    ax.add_patch(btn_enroll)
    ax.text(3.17, 6.65, "|| Pause Pendant (<50ms)", ha="center", va="center", color="#DC2626", fontsize=7.0, fontweight="bold")
    ax.text(6.77, 6.65, "Enroll (Phone Mic 16kHz)", ha="center", va="center", color="#2563EB", fontsize=7.0, fontweight="bold")

    # Review Queue Section
    ax.text(1.35, 6.06, "Review Queue (Uncertain Turns)", color="#1B365D", fontsize=8.5, fontweight="bold")

    items = [
        ("Turn #14 | 0.9s | ARGON: +0.12 | ECAPA: 0.51", "\"Haan, kal bhej dunga\"", 4.35),
        ("Turn #19 | 1.4s | ARGON: -0.08 | ECAPA: 0.48", "\"Theek hai, 5 baje milte hain\"", 2.55),
    ]
    for meta, quote, y0 in items:
        c = patches.FancyBboxPatch((1.3, y0), 7.4, 1.52, boxstyle="round,pad=0.05,rounding_size=0.14",
                                   facecolor="#FFFFFF", edgecolor="#E2E8F0", linewidth=1.2)
        ax.add_patch(c)
        ax.text(1.5, y0 + 1.25, meta, color="#64748B", fontsize=7.0)
        ax.text(1.5, y0 + 0.86, quote, color="#1E293B", fontsize=8.8, fontweight="bold")
        b_play = patches.FancyBboxPatch((1.5, y0 + 0.18), 1.55, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08",
                                        facecolor="#F1F5F9", edgecolor="#CBD5E1", linewidth=0.8)
        b_own = patches.FancyBboxPatch((3.2, y0 + 0.18), 1.80, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08",
                                       facecolor="#CCFBF1", edgecolor="#0D9488", linewidth=0.8)
        b_oth = patches.FancyBboxPatch((5.15, y0 + 0.18), 1.65, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08",
                                       facecolor="#DBEAFE", edgecolor="#2563EB", linewidth=0.8)
        b_noi = patches.FancyBboxPatch((6.95, y0 + 0.18), 1.55, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08",
                                       facecolor="#FEE2E2", edgecolor="#DC2626", linewidth=0.8)
        for b in (b_play, b_own, b_oth, b_noi):
            ax.add_patch(b)
        ax.text(2.27, y0 + 0.39, "▶ Play", ha="center", va="center", color="#1E293B", fontsize=7.2, fontweight="bold")
        ax.text(4.10, y0 + 0.39, "✓ Owner", ha="center", va="center", color="#0F766E", fontsize=7.2, fontweight="bold")
        ax.text(5.97, y0 + 0.39, "Other", ha="center", va="center", color="#1D4ED8", fontsize=7.2, fontweight="bold")
        ax.text(7.72, y0 + 0.39, "✕ Noise", ha="center", va="center", color="#B91C1C", fontsize=7.2, fontweight="bold")

    ax.text(5.0, 0.85, "Zero External Deps • ~51 KB Debug APK • Pure Java SDK 34",
            ha="center", va="center", color="#64748B", fontsize=7.0, style="italic")
    ax.text(5.0, 0.02, "[Representative UI — Zero-Dependency Android Companion App]",
            ha="center", va="bottom", color="#64748B", fontsize=7.5, style="italic")

    out_path = os.path.join(ASSETS_DIR, "android_app.png")
    fig.savefig(out_path, dpi=300, bbox_inches="tight", pad_inches=0.06, transparent=True)
    plt.close(fig)
    print(f"Saved {out_path}")


def make_mcp_mockup():
    fig, ax = plt.subplots(figsize=(7.6, 6.2), dpi=300)
    ax.set_xlim(0, 11.4)
    ax.set_ylim(0, 9.6)
    ax.axis("off")

    term = patches.FancyBboxPatch((0.2, 0.35), 11.0, 9.0, boxstyle="round,pad=0.08,rounding_size=0.22",
                                  facecolor="#0F172A", edgecolor="#334155", linewidth=2)
    ax.add_patch(term)
    bar = patches.FancyBboxPatch((0.2, 8.62), 11.0, 0.73, boxstyle="round,pad=0.0,rounding_size=0.18",
                                 facecolor="#1E293B", edgecolor="none")
    ax.add_patch(bar)
    for cx, col in [(0.65, "#EF4444"), (1.02, "#F59E0B"), (1.39, "#10B981")]:
        ax.add_patch(patches.Circle((cx, 8.98), 0.13, facecolor=col))
    ax.text(2.0, 8.98, "MCP Stdio Client — ShipV2/main.py mcp (SQLite + FTS5)",
            ha="left", va="center", color="#CBD5E1", fontsize=8.2, fontweight="bold")

    lines = [
        (8.12, "#38BDF8", "USER QUERY:", "bold"),
        (7.70, "#F8FAFC", "\"Kal shaam ke follow-ups aur tasks kya hain?\"", "normal"),
        (7.10, "#94A3B8", "-> search_signals(type='task|followup', sleep_day='2026-12-07')", "normal"),
        (6.68, "#94A3B8", "-> search_sessions(query='kal OR shaam OR bhej OR submit')", "normal"),
        (6.05, "#2DD4BF", "PROVENANCE-BACKED RESULTS (Trust Gate: ACCEPTED):", "bold"),
        (5.52, "#E2E8F0", "1. [TASK | owner | conf=0.94] Submit RKGIT project slides", "bold"),
        (5.12, "#94A3B8", "   Source: REC_00023_1796213544904 | 20:14:12 IST | T#08", "normal"),
        (4.72, "#CBD5E1", "   Quote: \"Main slides aaj raat final karke submit kar dunga.\"", "normal"),
        (4.12, "#E2E8F0", "2. [FOLLOW-UP | other->owner | conf=0.91] Lab report review", "bold"),
        (3.72, "#94A3B8", "   Source: REC_00025_1796213943282 | 18:42:05 IST | T#14", "normal"),
        (3.32, "#CBD5E1", "   Quote: \"Kal shaam 5 baje guide ko draft dikhana hai.\"", "normal"),
        (2.72, "#FBBF24", "3. [NEEDS_REVIEW | unc=1] Unverified short backchannel", "bold"),
        (2.32, "#94A3B8", "   Blocked from auto-tasking by signals.py Trust Gate", "normal"),
        (1.48, "#10B981", "STATUS: 0 fabricated claims • Full audio span provenance", "bold"),
        (1.02, "#64748B", "DB: ShipV2/brain2.db (FTS5 index, single blended spatial arm)", "normal"),
    ]
    for y, col, txt, wt in lines:
        ax.text(0.50, y, txt, color=col, fontsize=7.4, fontweight=wt, family="DejaVu Sans Mono")

    ax.text(5.7, 0.02, "[Representative UI — Live Stdio MCP Recall Output]",
            ha="center", va="bottom", color="#64748B", fontsize=7.5, style="italic")

    out_path = os.path.join(ASSETS_DIR, "mcp_recall.png")
    fig.savefig(out_path, dpi=300, bbox_inches="tight", pad_inches=0.06, transparent=True)
    plt.close(fig)
    print(f"Saved {out_path}")


if __name__ == "__main__":
    extract_rkgit_header()
    make_android_mockup()
    make_mcp_mockup()
