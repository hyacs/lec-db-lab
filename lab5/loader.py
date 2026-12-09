#!/usr/bin/env python3
"""
build_db.py: build the prepopulated Lab 5 database (hancipe.db).

Input (Kaggle: "Food Ingredients and Recipes Dataset with Images"):
  Food Ingredients and Recipe Dataset with Image Name Mapping.csv
  Food Images/<Image_Name>.jpg

Output:
  hancipe.db with one table, recipes. Images are stored as BLOBs.
  No FTS5 tables, vector tables or secondary indexes. Students create those.

Usage:
  python build_db.py                      # all recipes, images resized to 512px
  python build_db.py --limit 2000         # smaller DB for quick experiments
  python build_db.py --max-side 0         # keep original image bytes
"""
import argparse
import ast
import io
import os
import sqlite3
import sys

import pandas as pd
from PIL import Image

SCHEMA = """
CREATE TABLE recipes (
    id            INTEGER PRIMARY KEY,   -- rowid alias, not an extra index
    title         TEXT NOT NULL,
    ingredients   TEXT,                  -- one ingredient per line
    instructions  TEXT,
    image_name    TEXT,
    image         BLOB,                  -- JPEG bytes
    image_width   INTEGER,
    image_height  INTEGER
);
"""


def parse_list(s):
    """'["a", "b"]' -> 'a\\nb'; fall back to the raw string."""
    if not isinstance(s, str):
        return None
    try:
        items = ast.literal_eval(s)
        if isinstance(items, list):
            return "\n".join(str(x).strip() for x in items if str(x).strip())
    except (ValueError, SyntaxError):
        pass
    return s.strip()


def load_image(path, max_side):
    """Return (jpeg_bytes, width, height), or (None, None, None) if unreadable."""
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            if max_side and max(im.size) > max_side:
                im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=85)
            return buf.getvalue(), im.width, im.height
    except Exception:
        return None, None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="Food Ingredients and Recipe Dataset with Image Name Mapping.csv")
    ap.add_argument("--images", default="Food Images")
    ap.add_argument("--out", default="hancipe.db")
    ap.add_argument("--limit", type=int, default=0, help="0 = all rows")
    ap.add_argument("--max-side", type=int, default=512, help="resize longest side; 0 = no resize")
    args = ap.parse_args()

    if os.path.exists(args.out):
        os.remove(args.out)

    df = pd.read_csv(args.csv)
    df = df.dropna(subset=["Title", "Image_Name"])
    df = df[df["Image_Name"] != "#NAME?"]          # broken names in the source CSV
    if args.limit:
        df = df.head(args.limit)

    conn = sqlite3.connect(args.out)
    conn.executescript(SCHEMA)

    rows, skipped = [], 0
    for i, r in enumerate(df.itertuples(index=False), 1):
        path = os.path.join(args.images, f"{r.Image_Name}.jpg")
        if not os.path.exists(path):
            skipped += 1
            continue
        blob, w, h = load_image(path, args.max_side)
        if blob is None:
            skipped += 1
            continue
        rows.append((
            r.Title.strip(),
            parse_list(r.Cleaned_Ingredients) or parse_list(r.Ingredients),
            r.Instructions.strip() if isinstance(r.Instructions, str) else None,
            r.Image_Name,
            blob, w, h,
        ))
        if len(rows) >= 500:
            conn.executemany(
                "INSERT INTO recipes (title, ingredients, instructions, image_name, image, image_width, image_height) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
            conn.commit()
            rows.clear()
            print(f"  {i}/{len(df)} processed", file=sys.stderr)

    if rows:
        conn.executemany(
            "INSERT INTO recipes (title, ingredients, instructions, image_name, image, image_width, image_height) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.execute("VACUUM")

    n = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
    conn.close()
    size_mb = os.path.getsize(args.out) / 1e6
    print(f"Done: {n} recipes, {skipped} skipped (missing/broken image), {args.out} = {size_mb:.0f} MB")


if __name__ == "__main__":
    main()