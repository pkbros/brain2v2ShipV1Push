import os
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

from config import (
    ASSETS_DIR, CHARTS_DIR, OUTPUT_PPTX,
    SLIDE_W_IN, SLIDE_H_IN, MARGIN_L, CONTENT_W,
    BG_WHITE, CARD_BG, BORDER, NAVY, TEAL, BLUE, CORAL, AMBER,
    TEXT_DARK, TEXT_MUTED, FONT_FAMILY,
    STUDENTS, GUIDE_NAME, GUIDE_DESIGNATION, DEPARTMENT,
)


def rgb(hex_str: str) -> RGBColor:
    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def add_pic_fit(slide, img_path, x, y, max_w, max_h, center_x=True, center_y=True):
    with Image.open(img_path) as im:
        iw, ih = im.size
    ratio = min(max_w / iw, max_h / ih)
    w = iw * ratio
    h = ih * ratio
    px = x + (max_w - w) / 2 if center_x else x
    py = y + (max_h - h) / 2 if center_y else y
    return slide.shapes.add_picture(img_path, Inches(px), Inches(py), width=Inches(w), height=Inches(h))


def add_rect(slide, x, y, w, h, fill=None, line=None, line_pt=1.0, rounded=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        sh.adjustments[0] = 0.04
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = rgb(fill)
    else:
        sh.fill.background()
    if line:
        sh.line.color.rgb = rgb(line)
        sh.line.width = Pt(line_pt)
    else:
        sh.line.fill.background()
    return sh


def add_text(slide, x, y, w, h, text, size=12, bold=False, italic=False, color=TEXT_DARK,
             align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    lines = text.split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = line
        r.font.name = FONT_FAMILY
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.italic = italic
        r.font.color.rgb = rgb(color)
    return tb


def add_rich_bullets(slide, x, y, w, h, items, size=11.5, space_after=6, bullet="• "):
    """items: list of (bold_prefix, rest_text) or plain str"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = 1.15
        if isinstance(item, tuple):
            lead, rest = item
            r0 = p.add_run()
            r0.text = f"{bullet}{lead}"
            r0.font.name = FONT_FAMILY
            r0.font.size = Pt(size)
            r0.font.bold = True
            r0.font.color.rgb = rgb(NAVY)
            r1 = p.add_run()
            r1.text = rest
            r1.font.name = FONT_FAMILY
            r1.font.size = Pt(size)
            r1.font.bold = False
            r1.font.color.rgb = rgb(TEXT_DARK)
        else:
            r0 = p.add_run()
            r0.text = f"{bullet}{item}"
            r0.font.name = FONT_FAMILY
            r0.font.size = Pt(size)
            r0.font.color.rgb = rgb(TEXT_DARK)
    return tb


def add_header_footer(slide, slide_num, total_slides, title, category, subtitle=None):
    # White background
    bg = add_rect(slide, 0, 0, SLIDE_W_IN, SLIDE_H_IN, fill=BG_WHITE)
    # Category tag top-right
    add_text(slide, 7.50, 0.30, 2.05, 0.25, category.upper(), size=9.5, bold=True, color=TEAL, align=PP_ALIGN.RIGHT)
    # Title (auto-scale slightly for long titles so it stays on 1 line)
    t_size = 19.5 if len(title) > 46 else 21.5
    add_text(slide, MARGIN_L, 0.25, 7.10, 0.45, title, size=t_size, bold=True, color=NAVY)
    if subtitle:
        add_text(slide, MARGIN_L, 0.69, CONTENT_W, 0.24, subtitle, size=10.5, italic=True, color=TEXT_MUTED)
    # Accent divider
    add_rect(slide, MARGIN_L, 0.96, CONTENT_W, 0.025, fill=TEAL)
    # Footer hairline
    add_rect(slide, MARGIN_L, 7.08, CONTENT_W, 0.012, fill=BORDER)
    add_text(slide, MARGIN_L, 7.12, 6.50, 0.26, "Brain2 v2 | Department of CSE, RKGIT", size=9, color=TEXT_MUTED)
    add_text(slide, 7.50, 7.12, 2.05, 0.26, f"Slide {slide_num} / {total_slides}", size=9, bold=True, color=NAVY, align=PP_ALIGN.RIGHT)


def style_table_cell(cell, text, size=10, bold=False, color=TEXT_DARK, fill=None, align=PP_ALIGN.LEFT):
    if fill:
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(fill)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Inches(0.08)
    cell.margin_right = Inches(0.08)
    cell.margin_top = Inches(0.05)
    cell.margin_bottom = Inches(0.05)
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = 1.1
    r = p.add_run()
    r.text = text
    r.font.name = FONT_FAMILY
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = rgb(color)


def build_presentation():
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W_IN)
    prs.slide_height = Inches(SLIDE_H_IN)
    blank_layout = prs.slide_layouts[6]
    TOTAL = 16

    # =========================================================================
    # SLIDE 1: TITLE SLIDE (RKGIT Format)
    # =========================================================================
    s1 = prs.slides.add_slide(blank_layout)
    add_rect(s1, 0, 0, SLIDE_W_IN, SLIDE_H_IN, fill=BG_WHITE)
    add_pic_fit(s1, os.path.join(ASSETS_DIR, "rkit_header.png"), 0.30, 0.18, 9.40, 1.32)

    add_text(s1, 0.5, 1.68, 9.0, 0.40, DEPARTMENT, size=17, bold=True, color=TEXT_DARK, align=PP_ALIGN.CENTER)
    add_rect(s1, 2.5, 2.12, 5.0, 0.03, fill=TEAL)

    add_text(s1, 0.5, 2.30, 9.0, 0.42, "End Semester Project Presentation", size=20, bold=True, color=TEXT_DARK, align=PP_ALIGN.CENTER)
    add_text(s1, 0.5, 2.75, 9.0, 0.32, "on", size=16, italic=True, color=TEXT_MUTED, align=PP_ALIGN.CENTER)
    add_text(s1, 0.55, 3.12, 8.9, 0.95,
             "Brain2 v2: Dual-Witness Acoustic & Biometric\nPersonal Memory Pendant",
             size=24, bold=True, color=NAVY, align=PP_ALIGN.CENTER)
    add_text(s1, 0.5, 4.18, 9.0, 0.35,
             "Always-Worn 48 kHz Dual-Mic Hardware  •  3D Spatial Physics (ARGON)  •  ECAPA-TDNN  •  Local-First MCP Memory",
             size=11, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    # Bottom Student & Guide Cards
    add_rect(s1, 0.55, 4.95, 4.15, 1.85, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_rect(s1, 5.30, 4.95, 4.15, 1.85, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s1, 0.75, 5.08, 3.75, 0.32, "Submitted By (Students)", size=12.5, bold=True, color=NAVY)
    add_rich_bullets(s1, 0.75, 5.45, 3.75, 1.25, STUDENTS, size=11.5, space_after=5, bullet="• ")
    add_text(s1, 5.50, 5.08, 3.75, 0.32, "Under the Guidance of", size=12.5, bold=True, color=NAVY)
    add_rich_bullets(s1, 5.50, 5.45, 3.75, 1.25, [GUIDE_NAME, GUIDE_DESIGNATION, "Department of CSE, RKGIT"],
                     size=11.5, space_after=5, bullet="")

    add_text(s1, 0.5, 7.05, 9.0, 0.28, "December 2026  |  B.Tech Final Year Project", size=10, color=TEXT_MUTED, align=PP_ALIGN.CENTER)

    # =========================================================================
    # SLIDE 2: CONTENTS
    # =========================================================================
    s2 = prs.slides.add_slide(blank_layout)
    add_header_footer(s2, 2, TOTAL, "Contents", "Agenda", "End-to-end engineering lifecycle from empirical physics to ShipV2")
    agenda_left = [
        ("01", "Introduction & Literature Survey", "Slides 3–4"),
        ("02", "Project Objectives", "Slide 5"),
        ("03", "Methodology & Dual-Witness Pipeline", "Slides 6–7"),
        ("04", "Hardware & Software Use", "Slide 8"),
        ("05", "Requirement Specification & Analysis", "Slide 9"),
    ]
    agenda_right = [
        ("06", "DFD & Application Architecture", "Slide 10"),
        ("07", "Project Modules & Database Design", "Slide 11"),
        ("08", "Empirical Evaluation & Acoustic Physics", "Slides 12–13"),
        ("09", "Project Snapshots: Hardware, PCB & App", "Slides 14–15"),
        ("10", "References", "Slide 16"),
    ]
    for col_idx, col_items in enumerate([agenda_left, agenda_right]):
        cx = MARGIN_L + col_idx * 4.65
        for row_idx, (num, label, ref) in enumerate(col_items):
            cy = 1.25 + row_idx * 1.12
            add_rect(s2, cx, cy, 4.45, 0.94, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
            add_rect(s2, cx + 0.14, cy + 0.19, 0.56, 0.56, fill=NAVY if col_idx == 0 else TEAL, rounded=True)
            add_text(s2, cx + 0.14, cy + 0.25, 0.56, 0.44, num, size=14, bold=True, color=BG_WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
            add_text(s2, cx + 0.82, cy + 0.16, 3.50, 0.42, label, size=12.5, bold=True, color=TEXT_DARK)
            add_text(s2, cx + 0.82, cy + 0.56, 3.50, 0.28, ref, size=10, italic=True, color=TEXT_MUTED)

    # =========================================================================
    # SLIDE 3: INTRODUCTION
    # =========================================================================
    s3 = prs.slides.add_slide(blank_layout)
    add_header_footer(s3, 3, TOTAL, "Introduction: Always-On Personal Memory", "Overview",
                      "Solving real-world 'who spoke?' attribution in noisy multi-speaker conversations")
    kpis = [
        ("90.0%", "Decided Attribution\nAccuracy (vs 91.4% ceil)", TEAL),
        ("98.6%", "Turn Coverage\n(Only 8/573 abstained)", NAVY),
        ("100%", "Primary Wearer ID\n(34/34 campus recs)", BLUE),
        ("25", "Enrolled Subjects\n(573 verified lines)", TEAL),
    ]
    for i, (val, desc, col) in enumerate(kpis):
        kx = MARGIN_L + i * 2.31
        add_rect(s3, kx, 1.18, 2.16, 1.32, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
        add_rect(s3, kx, 1.18, 2.16, 0.07, fill=col)
        add_text(s3, kx + 0.1, 1.32, 1.96, 0.52, val, size=24, bold=True, color=col, align=PP_ALIGN.CENTER)
        add_text(s3, kx + 0.1, 1.88, 1.96, 0.52, desc, size=10, color=TEXT_DARK, align=PP_ALIGN.CENTER)

    # Left & Right cards
    add_rect(s3, MARGIN_L, 2.72, 4.42, 4.15, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_rect(s3, MARGIN_L, 2.72, 4.42, 0.42, fill=CORAL)
    add_text(s3, MARGIN_L + 0.15, 2.78, 4.12, 0.30, "The Core Problem", size=13, bold=True, color=BG_WHITE)
    add_rich_bullets(s3, MARGIN_L + 0.15, 3.28, 4.12, 3.45, [
        ("Who Spoke? Failure: ", "Wearables fail to separate owner vs. other in noisy daily life."),
        ("Loudness Fails: ", "Bystanders (+1.4 dB) and shirt rub (+3.1 dB) exceed owner RMS."),
        ("1-Mic Confound: ", "Far-field voiceprints degrade on <2.5 s turns and near-field bleed."),
        ("On-Device VAD Drops: ", "Edge gating fragments real speech into unusable clips."),
    ], size=11.5, space_after=10)

    rx = MARGIN_L + 4.68
    add_rect(s3, rx, 2.72, 4.42, 4.15, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_rect(s3, rx, 2.72, 4.42, 0.42, fill=TEAL)
    add_text(s3, rx + 0.15, 2.78, 4.12, 0.30, "The Brain2 v2 Solution", size=13, bold=True, color=BG_WHITE)
    add_rich_bullets(s3, rx + 0.15, 3.28, 4.12, 3.45, [
        ("Lossless Edge Capture: ", "Continuous 48 kHz stereo ESP32-S3 pendant with 0 B dropped."),
        ("Dual-Witness Physics: ", "3D Spatial ARGON (80 Hz–14 kHz) + 192-dim ECAPA-TDNN."),
        ("Hinglish Intelligence: ", "Vertex AI gemini-3.8-flash STT with sleep-day bucketing."),
        ("Local-First Memory: ", "Trust-gated tasks/memories in SQLite + FTS5 via MCP."),
    ], size=11.5, space_after=10)

    # =========================================================================
    # SLIDE 4: LITERATURE SURVEY
    # =========================================================================
    s4 = prs.slides.add_slide(blank_layout)
    add_header_footer(s4, 4, TOTAL, "Literature Survey", "Prior Work & Gaps",
                      "Comparison of speaker verification, diarization, VAD, and target-speaker extraction baselines")
    rows_data = [
        ["Research Paper / Baseline", "Author, Year, Venue", "Strengths / Gaps", "Limitation in Brain2 v2"],
        ["ECAPA-TDNN: Emphasized Channel Attention & Aggregation", "Desplanques et al., 2020, Interspeech",
         "Strong far-field embeddings; lacks chest-pendant spatial awareness",
         "Degrades on <2.5 s turns & borrowed-pendant edge cases without spatial fusion"],
        ["pyannote.audio: Neural Building Blocks for Diarization", "Bredin et al., 2020/2023, ICASSP / Interspeech",
         "Forms speaker clusters (A/B/C) but cannot identify the wearer",
         "Mixes ~8.6% of sub-second Hinglish backchannels ('Haan', 'Theek hai')"],
        ["Silero VAD: Pre-Trained Enterprise Voice Activity Detector", "Silero Team, 2021, GitHub / Tech Report",
         "Reliable speech gating; naive padding dilutes short-turn scores",
         "+300 ms padding dropped Join V1 accuracy to 62.5% before prob-weighting"],
        ["TSE-Pos-Neg-Enroll: Target Speaker Extraction (SOL_AREA)", "Xu et al., 1.88M params (CC-BY-NC-ND-4.0)",
         "Improves SI-SDR (+3.59 / +7.32 dB) on synthetic mixtures",
         "Failed retention-threshold tagging (45.65% recall); needs pos & neg refs"],
        ["Single-Mic & Body-Vibration Wearable Baselines", "Prior Wearables & Brain2 Phase 0 Trials, 2026",
         "Assumes bone vibration or loudness separates wearer",
         "MPU/Piezo swamped by rub/walk (5–15x); Resemblyzer hit 33.3% FP confound"],
    ]
    tbl_shape = s4.shapes.add_table(len(rows_data), 4, Inches(MARGIN_L), Inches(1.18), Inches(CONTENT_W), Inches(5.65))
    tbl = tbl_shape.table
    col_widths = [2.45, 1.75, 2.35, 2.55]
    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Inches(cw)
    for ri, rdata in enumerate(rows_data):
        for ci, val in enumerate(rdata):
            is_hdr = (ri == 0)
            fill = NAVY if is_hdr else (CARD_BG if ri % 2 == 1 else BG_WHITE)
            col = BG_WHITE if is_hdr else (NAVY if ci == 0 else TEXT_DARK)
            style_table_cell(tbl.cell(ri, ci), val, size=9.8 if not is_hdr else 10.5,
                             bold=(is_hdr or ci == 0), color=col, fill=fill)

    # =========================================================================
    # SLIDE 5: OBJECTIVE
    # =========================================================================
    s5 = prs.slides.add_slide(blank_layout)
    add_header_footer(s5, 5, TOTAL, "Project Objectives", "Goals",
                      "Four measurable engineering targets spanning edge hardware, DSP, biometrics, and local AI")
    objs = [
        ("O1", "Lossless Always-On Audio Capture",
         "Continuously record 48 kHz stereo audio on an ESP32-S3 chest pendant with 0 B dropped across 60 s gapless Wi-Fi chunks (11.52 MB) and zero loudness/VAD gating.", TEAL),
        ("O2", "High-Accuracy Dual-Witness Attribution",
         "Fuse 3D acoustic spatial physics (ARGON) with 192-dim volume-normalized ECAPA-TDNN cluster scoring to exceed 88% overall accuracy in noisy multi-speaker environments.", NAVY),
        ("O3", "Local-First Hinglish Memory & MCP Recall",
         "Transcribe Hinglish/English/Hindi via Vertex AI gemini-3.8-flash (sleep-day rule), extract trust-gated signals into SQLite + FTS5, and expose natural-language recall via MCP.", BLUE),
        ("O4", "Blind-Spot-Free Custom Hardware",
         "Eliminate the 3D-printed pendant's 27.3° right-side blind spot via custom 2-layer (40×50 mm) and 4-layer KiCad PCBs with vertically aligned INMP441 mics (DX=0, DY=44 mm).", TEAL),
    ]
    for idx, (badge, title, desc, col) in enumerate(objs):
        col_i = idx % 2
        row_i = idx // 2
        ox = MARGIN_L + col_i * 4.65
        oy = 1.22 + row_i * 2.85
        add_rect(s5, ox, oy, 4.45, 2.65, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
        add_rect(s5, ox + 0.18, oy + 0.22, 0.56, 0.42, fill=col, rounded=True)
        add_text(s5, ox + 0.18, oy + 0.25, 0.56, 0.36, badge, size=13, bold=True, color=BG_WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        add_text(s5, ox + 0.85, oy + 0.22, 3.42, 0.44, title, size=13.5, bold=True, color=NAVY, valign=MSO_ANCHOR.MIDDLE)
        add_text(s5, ox + 0.18, oy + 0.82, 4.08, 1.68, desc, size=11.5, color=TEXT_DARK)

    # =========================================================================
    # SLIDE 6: METHODOLOGY (1/2) — KILLED HYPOTHESES
    # =========================================================================
    s6 = prs.slides.add_slide(blank_layout)
    add_header_footer(s6, 6, TOTAL, "Methodology (1/2): Empirical Evolution & Killed Hypotheses", "Evidence-Driven",
                      "Every rejected approach was killed by measured bench or field failure before pivoting")
    add_pic_fit(s6, os.path.join(CHARTS_DIR, "chart_killed_hypotheses.png"), MARGIN_L, 1.15, 5.85, 5.70)
    add_rect(s6, 6.45, 1.20, 3.10, 5.60, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s6, 6.60, 1.32, 2.80, 0.32, "Key Empirical Kills", size=13, bold=True, color=CORAL)
    add_rich_bullets(s6, 6.60, 1.72, 2.80, 4.95, [
        ("4 Hardware Kills: ", "MPU6500 (5–15x walk), Piezo (3.9–5.9x rub), Jaw-band (r=0.08), and 1-mic loudness (0.204 vs 0.214 RMS)."),
        ("On-Device VAD Killed: ", "Fragmented a 1-hr meetup into 2 min of staccato clips -> lossless capture."),
        ("Resemblyzer Confound: ", "Scored friend wearing pendant (0.8168) higher than owner (0.7910)."),
        ("LLM Arbiter Retired: ", "Capped at 53%–69% on attribution; restricted strictly to signal extraction."),
    ], size=10.8, space_after=10)

    # =========================================================================
    # SLIDE 7: METHODOLOGY (2/2) — DUAL-WITNESS PIPELINE
    # =========================================================================
    s7 = prs.slides.add_slide(blank_layout)
    add_header_footer(s7, 7, TOTAL, "Methodology (2/2): Dual-Witness Pipeline (ShipV2)", "Architecture",
                      "Combining 3D acoustic geometry (ARGON) with volume-invariant biometrics (ECAPA-TDNN)")
    add_pic_fit(s7, os.path.join(CHARTS_DIR, "diagram_dual_witness.png"), MARGIN_L, 1.12, CONTENT_W, 3.92)
    cards_s7 = [
        ("1. Blended Spatial (ARGON)", "Frame-level fusion 0.5·m_0ms + 0.5·m_150ms across 80 Hz–14 kHz halves DB rows & LLM calls.", TEAL),
        ("2. Biometric Margin (ECAPA)", "Pure-PyTorch 192-dim model (0.10 RMS norm) achieves a +0.31 cosine margin (+0.6655 vs +0.3565).", BLUE),
        ("3. Cluster Resolution", "SingleWearer_Cluster merges diarization splits (sim ≥ 0.55) with spatial_line_fallback (<2.5 s).", NAVY),
    ]
    for i, (t, d, c) in enumerate(cards_s7):
        cx = MARGIN_L + i * 3.08
        add_rect(s7, cx, 5.18, 2.94, 1.72, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
        add_rect(s7, cx, 5.18, 2.94, 0.06, fill=c)
        add_text(s7, cx + 0.12, 5.30, 2.70, 0.32, t, size=11.5, bold=True, color=c)
        add_text(s7, cx + 0.12, 5.65, 2.70, 1.18, d, size=10.3, color=TEXT_DARK)

    # =========================================================================
    # SLIDE 8: HARDWARE & SOFTWARE USE
    # =========================================================================
    s8 = prs.slides.add_slide(blank_layout)
    add_header_footer(s8, 8, TOTAL, "Hardware & Software Use", "Tech Stack",
                      "Custom KiCad hardware, dual-core FreeRTOS firmware, pure Java Android relay, and local AI")
    hw_items = [
        ("MCU: ", "ESP32-S3-WROOM-1-N8R2 (Dual-core, 8 MB Flash, QSPI PSRAM, Wi-Fi/BLE)"),
        ("Microphones: ", "2× Bare Bottom-Port INMP441 I2S MEMS (48 kHz stereo, 1.2 mm NPTH holes)"),
        ("Power & USB: ", "TP4056 + DW01A + FS8205A protection, MT3608 boost, AP2112K-3.3 LDO, CH343P USB-C"),
        ("Storage & PCBs: ", "20 MHz SPI microSD; Custom 40×50 mm 2-Layer (0 DRC) & 4-Layer PCBs (DX=0, DY=44 mm)"),
    ]
    sw_items = [
        ("Firmware: ", "Arduino/FreeRTOS C++ (pendant_v1.ino, Core-1 audio / Core-0 async SD & TCP_NODELAY)"),
        ("Mobile Relay: ", "Pure Java Android SDK 34 (~51 KB zero-dep APK, :8080 HTTP server, Review Queue)"),
        ("AI / DSP: ", "Python, PyTorch (Silero VAD + 192-dim ECAPA-TDNN), NumPy/SciPy (ARGON), Vertex 3.8-flash"),
        ("Storage & Recall: ", "SQLite + FTS5 (store.py, memory_store.py), HTTP API (:8765), Cloudflare Tunnel, MCP"),
    ]
    for col_i, (hdr_t, hdr_c, items) in enumerate([("Hardware Stack", NAVY, hw_items), ("Software Stack", TEAL, sw_items)]):
        cx = MARGIN_L + col_i * 4.65
        add_rect(s8, cx, 1.22, 4.45, 5.62, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
        add_rect(s8, cx, 1.22, 4.45, 0.46, fill=hdr_c)
        add_text(s8, cx + 0.16, 1.29, 4.13, 0.34, hdr_t, size=13.5, bold=True, color=BG_WHITE)
        add_rich_bullets(s8, cx + 0.16, 1.85, 4.13, 4.80, items, size=11.5, space_after=14)

    # =========================================================================
    # SLIDE 9: SRS & ENGINEERING LAWS
    # =========================================================================
    s9 = prs.slides.add_slide(blank_layout)
    add_header_footer(s9, 9, TOTAL, "Requirement Specification & Engineering Laws", "SRS",
                      "Functional & non-functional requirements alongside 5 non-negotiable empirical rules")
    add_rect(s9, MARGIN_L, 1.18, 4.45, 3.58, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s9, MARGIN_L + 0.15, 1.28, 4.15, 0.32, "Functional Requirements", size=13, bold=True, color=NAVY)
    add_rich_bullets(s9, MARGIN_L + 0.15, 1.65, 4.15, 3.00, [
        ("Continuous Capture: ", "48 kHz stereo 60 s chunks (11.52 MB) with GET /hello clock sync & sleep-day bucketing."),
        ("Recall-First VAD: ", "2-tier Silero (0.5/0.2 hysteresis) cuts quiet upload by ~94%."),
        ("Signals & MCP: ", "Hinglish STT + trust-gated task/memory/followup/review extraction & FTS5 recall."),
    ], size=10.8, space_after=8)

    rx9 = MARGIN_L + 4.65
    add_rect(s9, rx9, 1.18, 4.45, 3.58, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s9, rx9 + 0.15, 1.28, 4.15, 0.32, "Non-Functional Requirements", size=13, bold=True, color=TEAL)
    add_rich_bullets(s9, rx9 + 0.15, 1.65, 4.15, 3.00, [
        ("Zero-Drop Integrity: ", "0 B dropped; 4.5-hr continuous battery verified (506 MB / 264 min on 800 mAh)."),
        ("Low Latency Control: ", "<50 ms mid-upload remote pause; Core-1/Core-0 isolation."),
        ("Local-First & UTF-8: ", "Full SQLite ownership; explicit UTF-8 writes for Devanagari/Hinglish on Windows."),
    ], size=10.8, space_after=8)

    # Bottom 5 Non-Negotiable Laws
    add_rect(s9, MARGIN_L, 4.92, CONTENT_W, 1.98, fill="#FEF2F2", line=BORDER, line_pt=1.0, rounded=True)
    add_rect(s9, MARGIN_L, 4.92, 0.10, 1.98, fill=CORAL)
    add_text(s9, MARGIN_L + 0.22, 5.00, 8.70, 0.30, "5 Non-Negotiable Proven Engineering Laws", size=12.5, bold=True, color=CORAL)
    laws = [
        "1. Loudness/energy gating is permanently banned (energy_floor = 0.0).",
        "2. Never drop audio — uncertain turns route to needs_review, never silent deletion.",
        "3. Never use raw Resemblyzer embeddings on pendant audio (channel confound).",
        "4. ESP32-S3 N8R2 requires PSRAM=enabled (QSPI, never OPI) & non-blocking Core-1 I2S.",
        "5. Vertex AI gemini-3.8-flash requires global endpoint and <130K prompt token budget.",
    ]
    add_rich_bullets(s9, MARGIN_L + 0.22, 5.32, 8.70, 1.52, laws, size=10.2, space_after=2, bullet="")

    # =========================================================================
    # SLIDE 10: DFD & ARCHITECTURE
    # =========================================================================
    s10 = prs.slides.add_slide(blank_layout)
    add_header_footer(s10, 10, TOTAL, "Data Flow Diagram & System Architecture", "DFD",
                      "5-stage local-first pipeline from ESP32-S3 edge capture to MCP natural-language recall")
    add_pic_fit(s10, os.path.join(CHARTS_DIR, "diagram_dfd_architecture.png"), MARGIN_L, 1.15, CONTENT_W, 4.35)
    badges_s10 = [
        ("Edge Reliability", "1 MB PSRAM ring (5.3 s) + 10 s r+ header checkpoints + 60 s FAT commits.", NAVY),
        ("Relay Resilience", "Offline phone-side pending_chunks/ queue auto-syncs via Cloudflare Tunnel (brain2.mind2.xyz).", BLUE),
        ("Cost Efficiency", "Silero VAD cuts quiet-hour upload by 94%; ShipV2 blended detector cuts LLM calls by 50%.", TEAL),
    ]
    for i, (t, d, c) in enumerate(badges_s10):
        bx = MARGIN_L + i * 3.08
        add_rect(s10, bx, 5.65, 2.94, 1.25, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
        add_rect(s10, bx, 5.65, 2.94, 0.06, fill=c)
        add_text(s10, bx + 0.12, 5.76, 2.70, 0.28, t, size=11.5, bold=True, color=c)
        add_text(s10, bx + 0.12, 6.06, 2.70, 0.78, d, size=10.0, color=TEXT_DARK)

    # =========================================================================
    # SLIDE 11: DATABASE DESIGN & MODULES
    # =========================================================================
    s11 = prs.slides.add_slide(blank_layout)
    add_header_footer(s11, 11, TOTAL, "Database Schema & Software Modules", "Modules & DB",
                      "SQLite + FTS5 provenance schema paired with modular ShipV2 Python & Android components")
    add_pic_fit(s11, os.path.join(CHARTS_DIR, "diagram_db_schema.png"), MARGIN_L, 1.18, 5.45, 5.68)
    add_rect(s11, 6.05, 1.20, 3.50, 5.65, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s11, 6.20, 1.32, 3.20, 0.34, "Core Software Modules", size=13, bold=True, color=NAVY)
    add_rich_bullets(s11, 6.20, 1.72, 3.20, 5.00, [
        ("detectors.py: ", "brain2_v2_blended acoustic spatial physics (ARGON)."),
        ("ecapa_resolution.py: ", "SingleWearer_Cluster biometric + spatial split-merge."),
        ("signals.py: ", "Holistic session extraction with code-enforced trust gating (task, memory, followup, review)."),
        ("memory_store.py & mcp_server.py: ", "SQLite + FTS5 full-text recall exposed via stdio MCP."),
        ("android_app/: ", "Normal | Research modes, phone-mic enrollment, clip playback & 1-tap Review Queue."),
    ], size=10.8, space_after=10)

    # =========================================================================
    # SLIDE 12: BENCHMARK RESULTS (1/2)
    # =========================================================================
    s12 = prs.slides.add_slide(blank_layout)
    add_header_footer(s12, 12, TOTAL, "Campus Benchmark: 25 Subjects, 34 Recordings, 573 Lines", "Evaluation 1/2",
                      "Verified across 23 active wearers in real-world noisy campus environments (2026-12-07)")
    add_pic_fit(s12, os.path.join(CHARTS_DIR, "chart_campus_benchmark.png"), MARGIN_L, 1.15, 5.00, 4.95)
    add_pic_fit(s12, os.path.join(CHARTS_DIR, "chart_shipv2_head_to_head.png"), 5.58, 1.15, 3.97, 4.95)

    add_rect(s12, MARGIN_L, 6.22, CONTENT_W, 0.72, fill=NAVY, rounded=True)
    add_text(s12, MARGIN_L + 0.18, 6.28, CONTENT_W - 0.36, 0.60,
             "ShipV2 delivers a +18.6% to +27.5% accuracy jump over 1-mic baselines, achieves 17W–2T–0L against ShipV1, and reaches within 1.4% of Gemini's 91.4% theoretical diarization ceiling.",
             size=11.0, bold=True, color=BG_WHITE, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)

    # =========================================================================
    # SLIDE 13: ACOUSTIC PHYSICS DEEP-DIVE (2/2)
    # =========================================================================
    s13 = prs.slides.add_slide(blank_layout)
    add_header_footer(s13, 13, TOTAL, "Acoustic Physics Breakthrough (ARGON_AREA)", "Evaluation 2/2",
                      "Full-bandwidth (80 Hz–14 kHz) discoveries & bilateral edge-stopping filtering across 5,500 frames")
    add_pic_fit(s13, os.path.join(CHARTS_DIR, "chart_argon_frequency_auc.png"), MARGIN_L, 1.15, 4.55, 4.35)
    add_pic_fit(s13, os.path.join(CHARTS_DIR, "chart_bilateral_fpr.png"), 5.12, 1.15, 4.43, 4.35)

    add_rect(s13, MARGIN_L, 5.62, 4.45, 1.30, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s13, MARGIN_L + 0.14, 5.70, 4.17, 0.26, "Comb & Diffraction Physics", size=11.5, bold=True, color=NAVY)
    add_text(s13, MARGIN_L + 0.14, 5.98, 4.17, 0.88,
             "~17 cm sternum/chin reflection creates an 800–1200 Hz destructive notch (0.724 AUC), solved via ArgonTemplates12 + 9–14 kHz chin shadow (0.890 AUC).",
             size=10.2, color=TEXT_DARK)

    add_rect(s13, 5.10, 5.62, 4.45, 1.30, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_text(s13, 5.24, 5.70, 4.17, 0.26, "Edge-Stopping Filtering", size=11.5, bold=True, color=TEAL)
    add_text(s13, 5.24, 5.98, 4.17, 0.88,
             "Replacing boxcar averaging (43.1% FPR) with bilateral median-anchored filtering slashes FPR to 3.8% (93.9% recall) and 0/652 absent-owner FPs.",
             size=10.2, color=TEXT_DARK)

    # =========================================================================
    # SLIDE 14: PROJECT SNAPSHOTS (1/2) — HARDWARE & PCBs
    # =========================================================================
    s14 = prs.slides.add_slide(blank_layout)
    add_header_footer(s14, 14, TOTAL, "Project Snapshots: Hardware & Custom KiCad PCBs", "Snapshots 1/2",
                      "Production-ready 2-layer and 4-layer KiCad boards eliminating the prototype right-side blind spot")
    add_rect(s14, MARGIN_L, 1.18, 4.45, 4.60, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_pic_fit(s14, os.path.join(ASSETS_DIR, "pcb_2layer.png"), MARGIN_L + 0.12, 1.28, 4.21, 3.85)
    add_text(s14, MARGIN_L + 0.12, 5.20, 4.21, 0.50,
             "40×50 mm 2-Layer PCB (Design/PCB/): 53 footprints, 38 nets, DRC 0/0, JLCPCB Gerbers ready.",
             size=10.2, bold=True, color=NAVY, align=PP_ALIGN.CENTER)

    rx14 = MARGIN_L + 4.65
    add_rect(s14, rx14, 1.18, 4.45, 4.60, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_pic_fit(s14, os.path.join(ASSETS_DIR, "pcb_4layer.png"), rx14 + 0.12, 1.28, 4.21, 3.85)
    add_text(s14, rx14 + 0.12, 5.20, 4.21, 0.50,
             "4-Layer KiCad PCB (pcb_v2/): Dedicated In1.Cu GND & In2.Cu PWR planes, BOM/CPL verified.",
             size=10.2, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    add_rect(s14, MARGIN_L, 5.92, CONTENT_W, 1.00, fill="#F0FDFA", line=TEAL, line_pt=1.2, rounded=True)
    add_text(s14, MARGIN_L + 0.18, 6.00, CONTENT_W - 0.36, 0.84,
             "Prototype Limitation Fixed: 3D-printed enclosure (27.3° tilt, 32.6 mm) had a right-side TDoA blind spot (+92 µs friend vs +85 µs owner). Both custom PCBs align bare INMP441s vertically behind 1.2 mm NPTH holes at DX = 0, DY = 44 mm, permanently eliminating lateral ambiguity.",
             size=10.5, bold=True, color=TEXT_DARK, valign=MSO_ANCHOR.MIDDLE)

    # =========================================================================
    # SLIDE 15: PROJECT SNAPSHOTS (2/2) — ANDROID APP & MCP RECALL
    # =========================================================================
    s15 = prs.slides.add_slide(blank_layout)
    add_header_footer(s15, 15, TOTAL, "Project Snapshots: Companion App & MCP Recall", "Snapshots 2/2",
                      "Zero-dependency Android relay (~51 KB APK) & live stdio MCP natural-language memory retrieval")
    add_rect(s15, MARGIN_L, 1.18, 4.45, 5.70, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_pic_fit(s15, os.path.join(ASSETS_DIR, "android_app.png"), MARGIN_L + 0.12, 1.26, 4.21, 4.75)
    add_text(s15, MARGIN_L + 0.15, 6.10, 4.15, 0.68,
             "Android Relay (ShipV1/android_app/): Local :8080 receiver, Normal | Research tabs, 16 kHz phone enrollment, & 1-tap Review Queue.",
             size=10.2, bold=True, color=NAVY, align=PP_ALIGN.CENTER)

    rx15 = MARGIN_L + 4.65
    add_rect(s15, rx15, 1.18, 4.45, 5.70, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_pic_fit(s15, os.path.join(ASSETS_DIR, "mcp_recall.png"), rx15 + 0.12, 1.26, 4.21, 4.75)
    add_text(s15, rx15 + 0.15, 6.10, 4.15, 0.68,
             "Live MCP Recall (ShipV2/main.py mcp): Verified Hinglish/English queries returning provenance-backed tasks & memories from SQLite + FTS5.",
             size=10.2, bold=True, color=TEAL, align=PP_ALIGN.CENTER)

    # =========================================================================
    # SLIDE 16: REFERENCES
    # =========================================================================
    s16 = prs.slides.add_slide(blank_layout)
    add_header_footer(s16, 16, TOTAL, "References", "Bibliography",
                      "Foundational acoustic, biometric, hardware, and protocol specifications")
    refs = [
        ("[1] ", "B. Desplanques, J. Thienpondt, and K. Demuynck, \"ECAPA-TDNN: Emphasized Channel Attention, Propagation and Aggregation in TDNN Based Speaker Verification,\" Proc. Interspeech, pp. 3830–3834, 2020."),
        ("[2] ", "H. Bredin et al., \"pyannote.audio: Neural Building Blocks for Speaker Diarization,\" Proc. IEEE ICASSP, pp. 7124–7128, 2020; and \"pyannote.audio 2.1 Speaker Diarization Pipeline,\" Interspeech, 2023."),
        ("[3] ", "Silero Team, \"Silero VAD: Pre-Trained Enterprise-Grade Voice Activity Detector,\" GitHub Repository, 2021."),
        ("[4] ", "Espressif Systems, ESP32-S3-WROOM-1 Series Datasheet & InvenSense, INMP441 Omnidirectional Microphone with Bottom Port and I2S Digital Output Datasheet."),
        ("[5] ", "Google Cloud Vertex AI, Gemini 3.x Flash Multimodal Audio Understanding & Diarization Documentation, 2026."),
        ("[6] ", "Anthropic / Open Standard, Model Context Protocol (MCP) Specification, 2024–2026."),
    ]
    add_rect(s16, MARGIN_L, 1.25, CONTENT_W, 5.55, fill=CARD_BG, line=BORDER, line_pt=1.0, rounded=True)
    add_rich_bullets(s16, MARGIN_L + 0.25, 1.48, CONTENT_W - 0.50, 5.15, refs, size=11.5, space_after=14, bullet="")

    os.makedirs(os.path.dirname(OUTPUT_PPTX), exist_ok=True)
    prs.save(OUTPUT_PPTX)
    print(f"Successfully built {OUTPUT_PPTX} ({TOTAL} slides)")


if __name__ == "__main__":
    build_presentation()
