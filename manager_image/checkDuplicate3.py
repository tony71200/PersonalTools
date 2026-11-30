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


_SOURCE_INPUTS = ("positive", "conditioning", "negative")
_TEXT_INPUTS = ("text", "text_g", "value")
MAX_TRACE_DEPTH = 25
EXIF_IFD = 0x8769
EXIF_USER_COMMENT = 37510


def _is_link(value):
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], (str, int))


def _resolve_text(graph, value, depth=0, seen=frozenset()):
    """Rebuild the string behind a ComfyUI input, or None if any node on the way is unknown.

    Never falls back to preview widgets: they can hold the prompt of an earlier run.
    """
    if isinstance(value, str):
        return value
    if not _is_link(value) or depth > MAX_TRACE_DEPTH:
        return None
    node_id = str(value[0])
    node = graph.get(node_id)
    if node_id in seen or not isinstance(node, dict):
        return None
    seen = seen | {node_id}
    inputs = node.get("inputs", {})

    if node.get("class_type") == "StringConcatenate":
        parts = [_resolve_text(graph, inputs.get(k, ""), depth + 1, seen) for k in ("string_a", "string_b")]
        if None in parts:
            return None
        delimiter = inputs.get("delimiter", "")
        return (delimiter if isinstance(delimiter, str) else "").join(p for p in parts if p)

    for key in _TEXT_INPUTS:
        if key in inputs:
            return _resolve_text(graph, inputs[key], depth + 1, seen)
    links = [v for v in inputs.values() if _is_link(v)]
    if len(links) == 1:  # reroute / single-branch switch
        return _resolve_text(graph, links[0], depth + 1, seen)
    return None


def trace_comfy_prompt(graph):
    """Return (positive, negative) traced from sampler/guider inputs; '' when not recoverable."""
    positives, negatives = [], []
    for node in graph.values():
        inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
        for key in _SOURCE_INPUTS:
            if _is_link(inputs.get(key)):
                text = _resolve_text(graph, inputs[key])
                if text and text.strip():
                    (negatives if key == "negative" else positives).append(text.strip())
    return max(positives, key=len, default=""), max(negatives, key=len, default="")


def _decode_user_comment(raw):
    """Decode an EXIF UserComment (how A1111 stores prompts in JPEG/WebP)."""
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, bytes):
        return ""
    if raw.startswith(b"UNICODE\0"):
        body = raw[8:]
        # Wrong byte order decodes without error into garbage, so guess it from the first byte.
        encoding = "utf-16-be" if body[:1] == b"\0" else "utf-16-le"
        return body.decode(encoding, errors="ignore")
    if raw.startswith(b"ASCII\0\0\0"):
        return raw[8:].decode("ascii", errors="ignore")
    return ""


def _comfy_graph(info):
    raw = info.get("prompt")
    if not isinstance(raw, str):
        return None
    try:
        graph = json.loads(raw)
    except ValueError:
        return None
    if isinstance(graph, dict) and any(isinstance(n, dict) and "class_type" in n for n in graph.values()):
        return graph
    return None


def read_generation_metadata(img):
    """Return {"format", "positive", "negative"} or None. Never reads the `workflow` chunk."""
    info = getattr(img, "info", None) or {}
    graph = _comfy_graph(info)

    text = info.get("parameters")
    if not isinstance(text, str) or not text.strip():
        try:
            text = _decode_user_comment(img.getexif().get_ifd(EXIF_IFD).get(EXIF_USER_COMMENT))
        except Exception:
            text = ""

    if text.strip():
        positive, negative = parse_a1111(text)
        fmt = "ComfyUI+A1111" if graph is not None else "A1111"
    elif graph is not None:
        positive, negative = trace_comfy_prompt(graph)
        fmt = "ComfyUI"
    else:
        return None
    return {"format": fmt, "positive": positive, "negative": negative}


MAX_RGB_DIST = (3 * 255.0 ** 2) ** 0.5
SSIM_C1 = (0.01 * 255.0) ** 2
SSIM_C2 = (0.03 * 255.0) ** 2


def cuda_available():
    if torch is None:
        return False
    try:
        return torch.cuda.is_available()
    except Exception:
        return False


def hamming_matrix(bits):
    """Pairwise Hamming distance of 0/1 rows via two matmuls (exact for 64-bit hashes)."""
    b = np.asarray(bits, dtype=np.float32)
    return b @ (1.0 - b).T + (1.0 - b) @ b.T


def prompt_similarity_matrix(token_lists):
    """Cosine similarity of word-count vectors: (N x N matrix, has_prompt bool vector)."""
    vocab = {}
    rows, cols, vals = [], [], []
    for i, tokens in enumerate(token_lists):
        counts = defaultdict(int)
        for tok in tokens:
            counts[vocab.setdefault(tok, len(vocab))] += 1
        for col, cnt in counts.items():
            rows.append(i)
            cols.append(col)
            vals.append(cnt)

    # shortcut: dense N x V matrix, fine below ~1000 images; switch to scipy.sparse if N*V gets huge.
    x = np.zeros((len(token_lists), max(len(vocab), 1)), dtype=np.float32)
    x[rows, cols] = vals
    has_prompt = x.sum(axis=1) > 0
    x /= np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    return np.clip(x @ x.T, 0.0, 1.0), has_prompt


def base_image_sim_matrix(p_hashes, d_hashes, colors, brightness):
    """0.50*hash + 0.15*color + 0.05*brightness similarity for every pair (same weights as v2)."""
    hash_sim = 0.5 * (1.0 - hamming_matrix(p_hashes) / 64.0) + 0.5 * (1.0 - hamming_matrix(d_hashes) / 64.0)
    c = np.asarray(colors, dtype=np.float32)
    color_sim = 1.0 - np.sqrt(((c[:, None, :] - c[None, :, :]) ** 2).sum(axis=-1)) / MAX_RGB_DIST
    b = np.asarray(brightness, dtype=np.float32).reshape(-1)
    bright_sim = 1.0 - np.abs(b[:, None] - b[None, :]) / 255.0
    return 0.50 * hash_sim + 0.15 * color_sim + 0.05 * bright_sim


def _ssim_map(mu_x, mu_y, mean_xx, mean_yy, mean_xy):
    """SSIM per window from local means; plain arithmetic so it works on numpy and torch."""
    sigma_x = mean_xx - mu_x * mu_x
    sigma_y = mean_yy - mu_y * mu_y
    sigma_xy = mean_xy - mu_x * mu_y
    numerator = (2.0 * mu_x * mu_y + SSIM_C1) * (2.0 * sigma_xy + SSIM_C2)
    denominator = (mu_x * mu_x + mu_y * mu_y + SSIM_C1) * (sigma_x + sigma_y + SSIM_C2)
    return numerator / denominator


def _box_mean7(a):
    """7x7 mean filter without padding (same output as avg_pool2d(kernel=7, stride=1))."""
    s = np.cumsum(np.cumsum(a, axis=1), axis=2)
    s = np.pad(s, ((0, 0), (1, 0), (1, 0)))
    return (s[:, 7:, 7:] - s[:, :-7, 7:] - s[:, 7:, :-7] + s[:, :-7, :-7]) / 49.0


def ssim_pairs_cpu(gray_images, pairs, batch_size=SSIM_CPU_BATCH_SIZE):
    """SSIM for each pair with numpy (float64 keeps the integral image exact enough)."""
    gray = np.asarray(gray_images, dtype=np.float64)
    pairs = np.asarray(pairs, dtype=np.int64).reshape(-1, 2)
    scores = np.empty((len(pairs),), dtype=np.float64)
    for start in tqdm(range(0, len(pairs), batch_size), desc="SSIM batches (CPU)"):
        batch = pairs[start:start + batch_size]
        x = gray[batch[:, 0]]
        y = gray[batch[:, 1]]
        ssim_map = _ssim_map(_box_mean7(x), _box_mean7(y), _box_mean7(x * x), _box_mean7(y * y), _box_mean7(x * y))
        scores[start:start + len(batch)] = ssim_map.mean(axis=(1, 2))
    return np.clip(scores, 0.0, 1.0)


def ssim_pairs_gpu(gray_images, pairs, batch_size=SSIM_BATCH_SIZE):
    """SSIM for each pair on CUDA; scores stay on the GPU until one final copy."""
    device = torch.device("cuda")
    images = torch.as_tensor(np.asarray(gray_images, dtype=np.float32), device=device).unsqueeze(1)
    pair_t = torch.as_tensor(np.asarray(pairs, dtype=np.int64).reshape(-1, 2), device=device)

    def pool(t):
        return F.avg_pool2d(t, kernel_size=7, stride=1)

    scores = []
    for start in tqdm(range(0, len(pair_t), batch_size), desc="SSIM batches (GPU)"):
        batch = pair_t[start:start + batch_size]
        x = images[batch[:, 0]]
        y = images[batch[:, 1]]
        scores.append(_ssim_map(pool(x), pool(y), pool(x * x), pool(y * y), pool(x * y)).mean(dim=(1, 2, 3)))
    if not scores:
        return np.empty((0,), dtype=np.float64)
    return torch.cat(scores).clamp(0.0, 1.0).cpu().numpy().astype(np.float64)


def find_duplicate_pairs(p_hashes, d_hashes, colors, brightness, gray_images, token_lists,
                         threshold, img_weight, use_gpu):
    """Return (K, 2) index pairs i < j whose final score reaches the threshold."""
    n = len(token_lists)
    if n < 2:
        return np.empty((0, 2), dtype=np.int64)
    meta_weight = 1.0 - img_weight

    t0 = time.perf_counter()
    base = base_image_sim_matrix(p_hashes, d_hashes, colors, brightness)
    prompt_sim, has_prompt = prompt_similarity_matrix(token_lists)
    both = has_prompt[:, None] & has_prompt[None, :]

    # Upper bound with SSIM = 1; prompt_sim is already exact, so this prunes before SSIM.
    upper = base + SSIM_WEIGHT
    max_final = np.where(both, img_weight * upper + meta_weight * prompt_sim, upper)
    candidates = np.argwhere(np.triu(max_final >= threshold, k=1))
    print(f"[time] score matrices: {time.perf_counter() - t0:.2f}s "
          f"({len(candidates)} / {n * (n - 1) // 2} pairs need SSIM)")
    if len(candidates) == 0:
        return np.empty((0, 2), dtype=np.int64)

    t0 = time.perf_counter()
    ssim = None
    if use_gpu:
        try:
            ssim = ssim_pairs_gpu(gray_images, candidates)
        except RuntimeError as e:  # CUDA OOM / driver errors are RuntimeError subclasses
            print(f"Warning: GPU SSIM failed ({e}). Falling back to CPU SSIM.")
    if ssim is None:
        ssim = ssim_pairs_cpu(gray_images, candidates)
    print(f"[time] SSIM: {time.perf_counter() - t0:.2f}s")

    i, j = candidates[:, 0], candidates[:, 1]
    image_score = base[i, j] + SSIM_WEIGHT * ssim
    final = np.where(both[i, j], img_weight * image_score + meta_weight * prompt_sim[i, j], image_score)
    return candidates[final >= threshold].astype(np.int64)
