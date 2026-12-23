import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
CHARTS_DIR = os.path.join(BASE_DIR, "generated_charts")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
QA_DIR = os.path.join(BASE_DIR, "qa")

OUTPUT_PPTX = os.path.join(OUTPUT_DIR, "Brain2_v2_RKGIT_EndSem_Dec2026.pptx")

# Slide geometry (4:3 RKGIT Standard)
SLIDE_W_IN = 10.0
SLIDE_H_IN = 7.5
MARGIN_L = 0.45
MARGIN_R = 0.45
CONTENT_W = 9.10

# Palette
BG_WHITE = "#FFFFFF"
CARD_BG = "#F8FAFC"
BORDER = "#E2E8F0"
NAVY = "#1B365D"
TEAL = "#0D9488"
BLUE = "#2563EB"
CORAL = "#DC2626"
AMBER = "#D97706"
TEXT_DARK = "#1E293B"
TEXT_MUTED = "#64748B"
SLATE_LIGHT = "#94A3B8"
CORAL_LIGHT = "#F87171"

FONT_FAMILY = "Calibri"

# Personal / Team Placeholders
STUDENTS = [
    "[Student Name 1 (Roll No.)]",
    "[Student Name 2 (Roll No.)]",
    "[Student Name 3 (Roll No.)]",
]
GUIDE_NAME = "[Guide Name]"
GUIDE_DESIGNATION = "[Designation]"
DEPARTMENT = "Department of Computer Science & Engineering"
INSTITUTION = "Raj Kumar Goel Institute of Technology (RKGIT), Ghaziabad"
