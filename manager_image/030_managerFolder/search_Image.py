"""Find where query images live in a folder tree by comparing small thumbnails (GPU if available).

Usage: python search_Image.py <root_folder> <query1> [query2 ...]
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import torch
from PIL import Image

EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MATCH = 0.8  # results ~0.88-0.92 for real matches, ~0.5 for the next best


def thumb(p):
    # shortcut: whole-image thumbnail match, misses flipped or heavily cropped copies; switch to CLIP if needed
    try:
        with Image.open(p) as im:
            im.draft("RGB", (128, 128))
            a = np.asarray(im.convert("RGB").resize((48, 64), Image.BILINEAR), np.float32).ravel()
        a -= a.mean()
        return a / (np.linalg.norm(a) + 1e-6)
    except Exception:
        return None


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")  # Windows cp1252 console can't print Vietnamese
    root, queries = sys.argv[1], sys.argv[2:]
    files = [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs
             if os.path.splitext(f)[1].lower() in EXTS]
    with ThreadPoolExecutor(16) as ex:
        vecs = list(ex.map(thumb, files))
    ok = [i for i, v in enumerate(vecs) if v is not None]
    if not ok:
        sys.exit(f"No readable images in {root}")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    db = torch.tensor(np.stack([vecs[i] for i in ok]), device=dev)
    print(f"scanned {len(ok)}/{len(files)} images on {dev}")
    for p in queries:
        v = thumb(p)
        print(f"\n{os.path.basename(p)}:")
        if v is None:
            print("  cannot read query image")
            continue
        s, idx = (db @ torch.tensor(v, device=dev)).topk(min(3, len(ok)))  # cosine similarity
        if s[0] < MATCH:
            print("  không tìm thấy")
        for val, i in zip(s.tolist(), idx.tolist()):
            print(f"  {val:.4f}  {files[ok[i]]}")


if __name__ == "__main__":
    main()
