import os
import subprocess
import pymupdf

from config import OUTPUT_PPTX, QA_DIR

SOFFICE = r"C:\Program Files\LibreOffice\program\soffice.com"


def render_qa():
    os.makedirs(QA_DIR, exist_ok=True)
    cmd = [SOFFICE, "--headless", "--norestore", "--convert-to", "pdf", OUTPUT_PPTX, "--outdir", QA_DIR]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)

    pdf_name = os.path.splitext(os.path.basename(OUTPUT_PPTX))[0] + ".pdf"
    pdf_path = os.path.join(QA_DIR, pdf_name)
    doc = pymupdf.open(pdf_path)
    print(f"PDF pages: {len(doc)}")
    for idx, page in enumerate(doc, start=1):
        pix = page.get_pixmap(dpi=150)
        out_png = os.path.join(QA_DIR, f"slide-{idx:02d}.png")
        pix.save(out_png)
        print(f"Rendered {out_png}")
    doc.close()


if __name__ == "__main__":
    render_qa()
