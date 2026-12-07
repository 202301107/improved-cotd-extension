#!/usr/bin/env python3
"""Regenerates numbers, tables, figures and compiles paper.typ -> Paper_IEEE.pdf (Typst)."""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
if "--fast" not in sys.argv:
    subprocess.run([sys.executable, "make_tables.py"], cwd=os.path.join(HERE, "analysis"), check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "make_figs.py"], cwd=os.path.join(HERE, "figs"), check=True, stdout=subprocess.DEVNULL)
import typst
out = os.path.join(os.path.dirname(HERE), "Paper_IEEE.pdf")
res = typst.compile_with_warnings(os.path.join(HERE, "paper.typ"), root=HERE)
pdf, warns = res if isinstance(res, tuple) else (res, [])
open(out, "wb").write(pdf)
for w in warns:
    print("warning:", getattr(w, "message", w))
import pymupdf
d = pymupdf.open(out)
print("compiled", out, len(d), "pages")
