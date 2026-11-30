# Install: pip install pillow imagehash numpy tqdm
# Optional GPU (CUDA SSIM): pip install torch --index-url https://download.pytorch.org/whl/cu121
"""
Duplicate image checker 3.

Input: folder path. Output: duplicate groups moved into <folder>/duplicate_groups/Group_N.

Changes from checkDuplicate2.py:
- reads the generation prompt per format (A1111, ComfyUI+A1111, ComfyUI) instead of
  concatenating every PNG chunk; the ComfyUI `workflow` JSON is never compared
- compares normalized positive prompts with word-count cosine similarity (one matmul)
- opens each image once and reads images in parallel threads
- N x N score matrices in numpy (fast below ~1000 images); SSIM on CUDA when torch + GPU
  are available and chosen, otherwise numpy SSIM. torch is optional.
"""

import json
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import imagehash
import numpy as np
from PIL import Image
from tqdm import tqdm

try:
    import torch
    import torch.nn.functional as F
except ImportError:  # GPU is optional; the CPU path only needs numpy
    torch = None
    F = None


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tiff", ".gif"}
SSIM_SIZE = (128, 128)
SSIM_BATCH_SIZE = 1024
SSIM_CPU_BATCH_SIZE = 128
SSIM_WEIGHT = 0.30

A1111_PARAM_KEYS = ("Steps", "Size", "Seed", "Sampler", "CFG scale", "Model", "Model hash", "Lora hashes", "Version")
_PARAM_LINE_RE = re.compile(r"^(?:%s): " % "|".join(re.escape(k) for k in A1111_PARAM_KEYS))
NEGATIVE_MARK = "Negative prompt:"

_EXTRA_NET_RE = re.compile(r"<(?:lora|lyco|hypernet):[^>]*>", re.IGNORECASE)
_WEIGHT_RE = re.compile(r":\s*-?\d+(?:\.\d+)?\s*(?=[)\]])")
_TOKEN_RE = re.compile(r"\w+")


def parse_a1111(text):
    """Split A1111 `parameters` text into (positive, negative)."""
    lines = text.replace("\r\n", "\n").split("\n")

    end = len(lines)
    for idx in range(len(lines) - 1, -1, -1):
        if not lines[idx].strip():
            continue
        if _PARAM_LINE_RE.match(lines[idx].strip()):
            end = idx
        break
    body = lines[:end]

    # The real marker is the LAST line starting with it; LLM prompts may contain it mid-line.
    neg_idx = None
    for idx in range(len(body) - 1, -1, -1):
        if body[idx].lstrip().startswith(NEGATIVE_MARK):
            neg_idx = idx
            break
    if neg_idx is None:
        return "\n".join(body).strip(), ""

    positive = "\n".join(body[:neg_idx]).strip()
    first_negative = body[neg_idx].lstrip()[len(NEGATIVE_MARK):]
    negative = "\n".join([first_negative] + body[neg_idx + 1:]).strip()
    return positive, negative


def normalize_prompt(text):
    """Lowercase word tokens without LoRA tags, attention weights or brackets."""
    text = _EXTRA_NET_RE.sub(" ", text or "").lower()
    text = _WEIGHT_RE.sub("", text)
    return _TOKEN_RE.findall(text)
