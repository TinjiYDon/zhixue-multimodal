# -*- coding: utf-8 -*-
from pathlib import Path
from docx import Document

root = Path(r"c:\Users\lenovo\Desktop\大创 zhixue")
src = next(p for p in root.glob("*.docx") if p.stat().st_size == 41285)
out = root / "zhixue-multimodal" / "docs" / "_draft2_extract.txt"
doc = Document(str(src))
lines = []
for i, p in enumerate(doc.paragraphs):
    style = p.style.name if p.style else ""
    lines.append(f"P{i}|{style}|{p.text}")
for ti, table in enumerate(doc.tables):
    lines.append(f"TABLE{ti}")
    for ri, row in enumerate(table.rows):
        cells = " || ".join(c.text.replace("\n", " / ") for c in row.cells)
        lines.append(f"  R{ri}|{cells}")
rels = [r for r in doc.part.rels.values() if "image" in r.reltype]
lines.append(f"IMAGES:{len(rels)}")
out.write_text("\n".join(lines), encoding="utf-8")
print("SRC", src.name)
print("OUT", out)
print("paragraphs", len(doc.paragraphs), "tables", len(doc.tables), "images", len(rels))
