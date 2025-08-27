#!/usr/bin/env python3
"""
pc24_qrh_to_json.py
----------------------------------
Extract performance tables from a PC‑24 QRH PDF into a structured JSON file
consumable by the SwiftUI app (PerfDataset schema).

Usage:
  python pc24_qrh_to_json.py --pdf QRH.pdf --out PerfDataset.json --pages 10-40,55-78

Requirements (install via pip):
  pip install pymupdf pillow pytesseract pdf2image numpy

Optional:
  - Install Tesseract OCR binary on your system and ensure it's in PATH.
  - On macOS: brew install tesseract
  - On Windows: https://github.com/UB-Mannheim/tesseract/wiki

Notes:
  - This script uses a hybrid approach: it prefers the PDF text layer (fast, precise),
    and falls back to OCR for image-only pages.
  - The parsing logic targets grid-like tables common in QRH (rows/cols of numbers).
  - You will likely need to adjust table detection regexes for your specific QRH layout.
  - Always validate the output against the QRH before operational use.
"""

import argparse, re, json, os, sys
from typing import List, Dict, Any, Tuple, Optional
import fitz  # PyMuPDF
from PIL import Image

try:
    import pytesseract
    TESS_AVAILABLE = True
except Exception:
    TESS_AVAILABLE = False

def get_text_or_ocr(page, dpi=200) -> str:
    text = page.get_text("text") or ""
    if len(text.strip()) >= 200:
        return text
    if not TESS_AVAILABLE:
        return text
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return pytesseract.image_to_string(img, config="--psm 6")

def parse_ranges(s: str, max_page: int):
    pages = set()
    for token in s.split(","):
        token = token.strip()
        if "-" in token:
            a,b = token.split("-",1)
            a,b = int(a), int(b)
            for p in range(min(a,b), max(a,b)+1):
                if 1 <= p <= max_page:
                    pages.add(p)
        else:
            p = int(token)
            if 1 <= p <= max_page:
                pages.add(p)
    return sorted(pages)

def detect_section_keys(text: str):
    flap = "15" if re.search(r"(?i)flaps?\s*15", text) else ("30" if re.search(r"(?i)flaps?\s*30", text) else "")
    runway = "WET" if re.search(r"(?i)\brunway\b.*\bwet\b|\bwet\b", text) else ("DRY" if re.search(r"(?i)\brunway\b.*\bdry\b|\bdry\b", text) else ("GRVL" if re.search(r"(?i)gravel|grvl", text) else ""))
    anti = "ON" if re.search(r"(?i)anti.?ice.*on|NAI\s+ON|IPS\s+ON", text) else ("OFF" if re.search(r"(?i)anti.?ice.*off|NAI\s+OFF|IPS\s+OFF", text) else "")
    return {"flap": flap, "runway": runway, "antiIce": anti}

def parse_nums(s):
    return [float(x) for x in re.findall(r"[-+]?\d+\.?\d*", s)]

def extract_number_grid(text: str):
    lines = [re.sub(r"[\t ]+", " ", l.strip()) for l in text.splitlines() if l.strip()]
    axes = {"weight_lb": [], "oat_c": [], "pressAlt_ft": []}
    header_idx = {}
    for i,l in enumerate(lines):
        if re.search(r"(?i)weight.*\(lb\)", l): header_idx["weight"] = i
        if re.search(r"(?i)(?:OAT|outside air temp|temp).*\(c\)", l): header_idx["oat"] = i
        if re.search(r"(?i)press(?:ure)?\s*alt|PA\s*\(ft\)", l): header_idx["pa"] = i
    if "weight" in header_idx: axes["weight_lb"] = parse_nums(lines[header_idx["weight"]])
    if "oat" in header_idx: axes["oat_c"] = parse_nums(lines[header_idx["oat"]])
    if "pa" in header_idx: axes["pressAlt_ft"] = parse_nums(lines[header_idx["pa"]])
    numerics = [(i, parse_nums(l)) for i,l in enumerate(lines) if len(parse_nums(l)) >= 4]
    if not axes["weight_lb"] and numerics: axes["weight_lb"] = numerics[0][1]
    if not axes["oat_c"] and len(numerics) >= 2: axes["oat_c"] = numerics[1][1]
    if not axes["pressAlt_ft"] and len(numerics) >= 3: axes["pressAlt_ft"] = numerics[2][1]
    Wx, Oy, Pz = len(axes["weight_lb"]), len(axes["oat_c"]), len(axes["pressAlt_ft"])
    if not Wx or not Oy or not Pz: return None
    start = min([header_idx.get("weight", 10**9), header_idx.get("oat", 10**9), header_idx.get("pa", 10**9)])
    rows = [parse_nums(l) for l in lines[start+1:] if len(parse_nums(l)) >= Wx]
    if len(rows) < Oy: return None
    layers, k = [], 0
    while k + Oy <= len(rows) and len(layers) < Pz:
        layer = [r[:Wx] for r in rows[k:k+Oy]]
        layers.append(layer)
        k += Oy
    if not layers: return None
    return {"axes": axes, "cube": layers}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", default="1-999")
    args = ap.parse_args()
    doc = fitz.open(args.pdf)
    max_page = len(doc)
    pages = parse_ranges(args.pages, max_page)
    dataset = {"meta": {"source": os.path.basename(args.pdf), "units": {"length":"ft","speed":"KIAS","temp":"C","weight":"lb","pressure":"ft"}}, "takeoff": [], "landing": []}
    for pno in pages:
        page = doc.load_page(pno-1)
        text = get_text_or_ocr(page)
        if not re.search(r"(?i)(take.?off|landing|field length|TOFL)", text):
            continue
        keys = detect_section_keys(text)
        grid = extract_number_grid(text)
        if not grid:
            continue
        entry = {
            "key": f"TO_FLAPS{keys['flap'] or 'UNK'}_{keys['runway'] or 'UNK'}_ANTIICE_{keys['antiIce'] or 'UNK'}",
            "flap": keys['flap'] or "",
            "runway": keys['runway'] or "",
            "antiIce": keys['antiIce'] or "",
            "notes": [f"Auto-extracted from page {pno}; review required."],
            "weight_lb": grid["axes"]["weight_lb"],
            "oat_c": grid["axes"]["oat_c"],
            "pressAlt_ft": grid["axes"]["pressAlt_ft"],
            "tofl_ft": grid["cube"]
        }
        # Heuristic routing: use 'landing' if landing keywords dominate
        landing_bias = len(re.findall(r"(?i)landing|LFL|LDR", text)) > len(re.findall(r"(?i)take.?off|TOFL", text))
        if landing_bias:
            # Rename field to 'lfl_ft' for landing entries (app expects landing arrays)
            entry_l = dict(entry)
            entry_l["lfl_ft"] = entry_l.pop("tofl_ft")
            dataset["landing"].append(entry_l)
        else:
            dataset["takeoff"].append(entry)
    with open(args.out, "w") as f:
        json.dump(dataset, f, indent=2)
    print(f"Wrote {args.out} with {len(dataset['takeoff'])} TO tables and {len(dataset['landing'])} LDG tables.")

if __name__ == "__main__":
    main()
