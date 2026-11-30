# checkDuplicate3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tạo `manager_image/checkDuplicate3.py`. Script này đọc đúng prompt của ảnh A1111 và ComfyUI, không đưa JSON workflow vào so sánh, và chạy folder 62 ảnh Krea2 dưới 1 phút (v2 mất khoảng 85 phút). torch không bắt buộc.

**Architecture:** Giữ khung của v2: hỏi input, quét folder, tính feature, lọc cặp, SSIM, UnionFind, move file. Có 3 thay đổi:
1. Parser metadata theo từng format, dò graph ComfyUI theo quy tắc chặt.
2. Mỗi ảnh chỉ mở một lần, nhiều ảnh được đọc song song bằng thread.
3. Ma trận N×N và bước lọc cặp chạy bằng numpy (1.000 ảnh mất 0,06 giây). Chỉ SSIM có 2 bản: torch/CUDA và numpy, dùng chung một hàm công thức.

**Tech Stack:** Python 3.12, numpy, Pillow, imagehash, tqdm, torch 2.5.1+cu121 (không bắt buộc), unittest.

**Spec:** `docs/superpowers/specs/2026-11-30-check-duplicate3-design.md`

## Global Constraints

- Tạo file mới `manager_image/checkDuplicate3.py`. Không sửa `checkDuplicate2.py`.
- Dòng đầu file: `# Install: pip install pillow imagehash numpy tqdm`. Dòng thứ hai: `# Optional GPU (CUDA SSIM): pip install torch --index-url https://download.pytorch.org/whl/cu121`.
- torch không bắt buộc. Import torch trong `try/except ImportError`. File phải import được và chạy được chế độ CPU khi chưa có torch. Không import trực tiếp `scipy` hay `skimage`.
- Text in ra màn hình và comment viết bằng tiếng Anh, giống v2.
- Không bao giờ đọc chunk `workflow` vào phần so sánh.
- Công thức điểm giống v2:
  - `base = 0.50*hash + 0.15*color + 0.05*bright`
  - `image = base + 0.30*ssim`
  - Cả hai ảnh có prompt thì `final = img_w*image + meta_w*prompt_sim`, ngược lại `final = image`. `meta_w = 1 - img_w`.
  - Ngưỡng mặc định 0.9, img_weight mặc định 0.1.
- SSIM: cửa sổ trung bình 7×7, `c1=(0.01*255)^2`, `c2=(0.03*255)^2`, ảnh xám 128×128. Batch GPU 1.024, batch CPU 128.
- Lệnh chạy test (PowerShell): `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
- Làm trên nhánh hiện tại `20261130_check-duplicate3`, commit sau mỗi task. Chỉ `git add` file của task, không add `.gitignore` đang sửa dở.
- Mọi commit message kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Lệnh commit trong từng task chỉ ghi dòng tiêu đề.

## File Structure

- `manager_image/checkDuplicate3.py`: script hoàn chỉnh, gồm các phần metadata, scoring, load và CLI.
- `manager_image/test_checkDuplicate3.py`: unit test và test tích hợp. Test cần ổ `H:` tự skip khi không có.
- `docs/20261130_manual_test_checkDuplicate3.html`: các bước manual test.

---

### Task 1: Khung file + `parse_a1111` + `normalize_prompt`

**Files:**
- Create: `manager_image/checkDuplicate3.py`
- Create: `manager_image/test_checkDuplicate3.py`

**Interfaces:**
- Produces:
  - `parse_a1111(text: str) -> tuple[str, str]`, trả về `(positive, negative)`.
  - `normalize_prompt(text: str | None) -> list[str]`.
  - Biến module `torch`, `F`: là `None` khi chưa cài torch.
  - Hằng số `IMAGE_EXTENSIONS`, `SSIM_SIZE`, `SSIM_BATCH_SIZE`, `SSIM_CPU_BATCH_SIZE`, `SSIM_WEIGHT`.

- [ ] **Step 1: Viết test lỗi**

Tạo `manager_image/test_checkDuplicate3.py`:

```python
import unittest

import checkDuplicate3 as cd3


SD_TEXT = (
    "<lora:leon:0.8>, (jieowon:1.2), 1boy, solo\n"
    "Negative prompt: logo, beard\n"
    "Steps: 25, Sampler: Euler a, CFG scale: 5, Seed: 2677294275, Size: 980x1216, Model: kage"
)
ZIMAGE_TEXT = (
    "IvanRyo, a guy.photo by pool\n"
    "<lora:Ivan:1>\n"
    "\n"
    "Negative prompt: \n"
    'Size: 896x1216, Lora hashes: "Ivan: 98aedf61d415"'
)
KREA2_TEXT = (
    "Aust1n. A 25yo young dude man. Outfit: black shirt. Negative prompt: Anime, illustration, CGI. "
    "He wears hpstr_brief.\n"
    "<lora:(Aust1n)Krea2_90:1>\n"
    "\n"
    "Negative prompt: \n"
    "Steps: 8, Sampler: euler, Schedule type: simple, CFG scale: 1.0, Seed: 121, Size: 768x1376"
)


class ParseA1111Test(unittest.TestCase):
    def test_standard_sd_text(self):
        self.assertEqual(
            cd3.parse_a1111(SD_TEXT),
            ("<lora:leon:0.8>, (jieowon:1.2), 1boy, solo", "logo, beard"),
        )

    def test_zimage_params_line_starts_with_size(self):
        self.assertEqual(
            cd3.parse_a1111(ZIMAGE_TEXT),
            ("IvanRyo, a guy.photo by pool\n<lora:Ivan:1>", ""),
        )

    def test_krea2_inline_negative_stays_in_positive(self):
        positive, negative = cd3.parse_a1111(KREA2_TEXT)
        self.assertTrue(positive.startswith("Aust1n. A 25yo young dude man."))
        self.assertIn("Negative prompt: Anime, illustration", positive)
        self.assertTrue(positive.endswith("<lora:(Aust1n)Krea2_90:1>"))
        self.assertEqual(negative, "")

    def test_prompt_line_with_colon_is_not_params_line(self):
        self.assertEqual(cd3.parse_a1111("a cat\nAppearance: tall"), ("a cat\nAppearance: tall", ""))

    def test_multiline_negative(self):
        self.assertEqual(cd3.parse_a1111("a\nNegative prompt: x\ny\nSteps: 1"), ("a", "x\ny"))

    def test_crlf_text(self):
        self.assertEqual(cd3.parse_a1111("a\r\nNegative prompt: b\r\nSteps: 1"), ("a", "b"))


class NormalizePromptTest(unittest.TestCase):
    def test_strips_extra_networks_weights_and_brackets(self):
        self.assertEqual(
            cd3.normalize_prompt("<lora:abc_v1:0.8>, (Handsome Man:1.2), ((long hair:1.5)), \\(smile\\)"),
            ["handsome", "man", "long", "hair", "smile"],
        )

    def test_keeps_aspect_ratio_numbers(self):
        self.assertEqual(cd3.normalize_prompt("portrait 9:16"), ["portrait", "9", "16"])

    def test_empty(self):
        self.assertEqual(cd3.normalize_prompt(""), [])
        self.assertEqual(cd3.normalize_prompt(None), [])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Chạy test để thấy lỗi**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: lỗi `ModuleNotFoundError: No module named 'checkDuplicate3'`

- [ ] **Step 3: Viết code tối thiểu**

Tạo `manager_image/checkDuplicate3.py`:

```python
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
```

- [ ] **Step 4: Chạy test để thấy pass**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: 9 test OK

- [ ] **Step 5: Commit**

```bash
git add manager_image/checkDuplicate3.py manager_image/test_checkDuplicate3.py
git commit -m "Add A1111 prompt parser for checkDuplicate3"
```

---

### Task 2: Dò graph ComfyUI (quy tắc chặt) + `read_generation_metadata`

**Files:**
- Modify: `manager_image/checkDuplicate3.py`: thêm code ngay sau `normalize_prompt`.
- Modify: `manager_image/test_checkDuplicate3.py`: thêm import và các class test, đặt trước khối `if __name__`.

**Interfaces:**
- Consumes: `parse_a1111` (Task 1).
- Produces:
  - `trace_comfy_prompt(graph: dict) -> tuple[str, str]`: trả về chuỗi rỗng khi không dựng lại được.
  - `_decode_user_comment(raw) -> str`.
  - `read_generation_metadata(img) -> dict | None`, dict có dạng `{"format": "A1111"|"ComfyUI+A1111"|"ComfyUI", "positive": str, "negative": str}`.

- [ ] **Step 1: Viết test lỗi**

Thêm các dòng sau vào đầu `test_checkDuplicate3.py`, ngay sau `import unittest`:

```python
import io
import json
import os

from PIL import Image
from PIL.PngImagePlugin import PngInfo
```

Thêm các class sau trước `if __name__ == "__main__":`:

```python
COMFY_GRAPH = {
    "1": {"class_type": "PrimitiveString", "inputs": {"value": "photo of a cat"}},
    "2": {"class_type": "StringConcatenate", "inputs": {"string_a": "Trigger", "string_b": ["1", 0], "delimiter": ". "}},
    "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["2", 0], "clip": ["9", 1]}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry", "clip": ["9", 1]}},
    "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0], "negative": ["4", 0], "seed": 1}},
    "9": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "x.safetensors"}},
}


def png_with_chunks(**chunks):
    info = PngInfo()
    for key, value in chunks.items():
        info.add_text(key, value)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, "PNG", pnginfo=info)
    buf.seek(0)
    return Image.open(buf)


class TraceComfyPromptTest(unittest.TestCase):
    def test_primitive_concat_clip_ksampler(self):
        self.assertEqual(cd3.trace_comfy_prompt(COMFY_GRAPH), ("Trigger. photo of a cat", "blurry"))

    def test_cycle_does_not_hang(self):
        graph = {
            "1": {"class_type": "Reroute", "inputs": {"input": ["2", 0]}},
            "2": {"class_type": "Reroute", "inputs": {"input": ["1", 0]}},
            "3": {"class_type": "KSampler", "inputs": {"positive": ["1", 0]}},
        }
        self.assertEqual(cd3.trace_comfy_prompt(graph), ("", ""))

    def test_dynamic_node_gives_empty_not_partial_or_stale_preview(self):
        # Real ZImage graphs: the preview widget kept an older prompt in 7/29 images.
        graph = {
            "7": {"class_type": "Text_Splitter", "inputs": {"txt_path": "x.txt", "Preview Positive Prompt": "stale"}},
            "8": {"class_type": "StringConcatenate", "inputs": {"string_a": "IvanRyo", "string_b": ["7", 0], "delimiter": "."}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["8", 0], "clip": ["9", 1]}},
            "5": {"class_type": "BasicGuider", "inputs": {"conditioning": ["3", 0], "model": ["9", 0]}},
            "9": {"class_type": "CheckpointLoaderSimple", "inputs": {}},
        }
        self.assertEqual(cd3.trace_comfy_prompt(graph)[0], "")

    def test_single_link_switch_is_followed_multi_link_is_not(self):
        graph = {
            "1": {"class_type": "PrimitiveString", "inputs": {"value": "a dog"}},
            "2": {"class_type": "PrimitiveString", "inputs": {"value": "a cat"}},
            "10": {"class_type": "Any Switch (rgthree)", "inputs": {"any_02": ["1", 0]}},
            "11": {"class_type": "ComfySwitchNode", "inputs": {"switch": True, "on_true": ["1", 0], "on_false": ["2", 0]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": ["10", 0]}},
            "4": {"class_type": "CLIPTextEncode", "inputs": {"text": ["11", 0]}},
            "5": {"class_type": "KSampler", "inputs": {"positive": ["3", 0], "negative": ["4", 0]}},
        }
        self.assertEqual(cd3.trace_comfy_prompt(graph), ("a dog", ""))


class DecodeUserCommentTest(unittest.TestCase):
    def test_unicode_big_endian(self):
        self.assertEqual(cd3._decode_user_comment(b"UNICODE\0" + "a dog".encode("utf-16-be")), "a dog")

    def test_unicode_little_endian(self):
        self.assertEqual(cd3._decode_user_comment(b"UNICODE\0" + "a dog".encode("utf-16-le")), "a dog")

    def test_ascii_and_garbage(self):
        self.assertEqual(cd3._decode_user_comment(b"ASCII\0\0\0a dog"), "a dog")
        self.assertEqual(cd3._decode_user_comment(None), "")
        self.assertEqual(cd3._decode_user_comment(b"\x00\x01"), "")


class ReadGenerationMetadataTest(unittest.TestCase):
    def test_a1111_only(self):
        meta = cd3.read_generation_metadata(png_with_chunks(parameters=SD_TEXT))
        self.assertEqual(meta["format"], "A1111")
        self.assertEqual(meta["negative"], "logo, beard")

    def test_comfy_with_a1111_uses_text_and_ignores_workflow(self):
        img = png_with_chunks(
            parameters=ZIMAGE_TEXT, prompt=json.dumps(COMFY_GRAPH), workflow=json.dumps({"nodes": [1] * 1000})
        )
        meta = cd3.read_generation_metadata(img)
        self.assertEqual(meta["format"], "ComfyUI+A1111")
        self.assertEqual(meta["positive"], "IvanRyo, a guy.photo by pool\n<lora:Ivan:1>")

    def test_comfy_graph_only(self):
        meta = cd3.read_generation_metadata(png_with_chunks(prompt=json.dumps(COMFY_GRAPH)))
        self.assertEqual(meta, {"format": "ComfyUI", "positive": "Trigger. photo of a cat", "negative": "blurry"})

    def test_no_metadata_and_bad_json(self):
        self.assertIsNone(cd3.read_generation_metadata(png_with_chunks()))
        self.assertIsNone(cd3.read_generation_metadata(png_with_chunks(prompt="{not json")))


SAMPLES = {
    r"H:\90_Archive\91_Generate_Image_Video\00060-20260102123420_66e3c1cf0a_2677294275.png":
        ("A1111", "<lora:leon_hart_style_r1:0.8>, (jieowon:1.2)"),
    r"H:\004_Learn\stablediff\ZImage_2026_09_18\ZImage_IvanRyo_2026_09_18_134006_00001.png":
        ("ComfyUI+A1111", "IvanRyo, a 25-year-olds asian guy.ultra HD 16K"),
    r"H:\004_Learn\stablediff\ZImage_2026_09_18\ZImage_IvanRyo_2026_09_18_160709_00001.png":
        ("ComfyUI+A1111", "IvanRyo, a 25-year-olds asian guy.photograph from a distance"),
    r"H:\00_Inbox\Krea2_2026_11_21_2\Krea2_T2I_v4_Aust1n_0_261121_121_00001.png":
        ("ComfyUI+A1111", "Aust1n. A 25yo young dude man."),
}
COMFY_FOLDERS = [r"H:\004_Learn\stablediff\ZImage_2026_09_18", r"H:\00_Inbox\Krea2_2026_11_21_2"]


@unittest.skipUnless(all(os.path.exists(p) for p in SAMPLES), "sample images on H: not available")
class RealSampleTest(unittest.TestCase):
    def test_formats_and_prompt_starts(self):
        for path, (fmt, start) in SAMPLES.items():
            with self.subTest(path=path), Image.open(path) as img:
                meta = cd3.read_generation_metadata(img)
                self.assertEqual(meta["format"], fmt)
                self.assertTrue(meta["positive"].startswith(start), meta["positive"][:120])
                self.assertLess(len(meta["positive"]), 5000)

    def test_krea2_keeps_inline_negative_text(self):
        path = r"H:\00_Inbox\Krea2_2026_11_21_2\Krea2_T2I_v4_Aust1n_0_261121_121_00001.png"
        with Image.open(path) as img:
            meta = cd3.read_generation_metadata(img)
        self.assertIn("Negative prompt: Anime", meta["positive"])
        self.assertEqual(meta["negative"], "")

    def test_traced_prompt_never_contradicts_parameters(self):
        checked = 0
        for folder in COMFY_FOLDERS:
            for name in sorted(os.listdir(folder)):
                if not name.lower().endswith(".png"):
                    continue
                with Image.open(os.path.join(folder, name)) as img:
                    info = dict(img.info)
                if "prompt" not in info or "parameters" not in info:
                    continue
                traced, _ = cd3.trace_comfy_prompt(json.loads(info["prompt"]))
                expected, _ = cd3.parse_a1111(info["parameters"])
                with self.subTest(name=name):
                    self.assertTrue(traced == "" or expected.startswith(traced[:60]), traced[:120])
                checked += 1
        self.assertGreater(checked, 0)
```

- [ ] **Step 2: Chạy test để thấy lỗi**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: các test mới lỗi `AttributeError: module 'checkDuplicate3' has no attribute 'trace_comfy_prompt'`, tương tự cho `_decode_user_comment` và `read_generation_metadata`. 9 test của Task 1 vẫn pass.

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào `checkDuplicate3.py`, ngay sau `normalize_prompt`:

```python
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
```

- [ ] **Step 4: Chạy test để thấy pass**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: tất cả OK. `RealSampleTest` chạy khi máy có ổ `H:`, nếu không thì báo skipped.

- [ ] **Step 5: Commit**

```bash
git add manager_image/checkDuplicate3.py manager_image/test_checkDuplicate3.py
git commit -m "Detect A1111/ComfyUI metadata format and trace ComfyUI prompts strictly"
```

---

### Task 3: Ma trận numpy + SSIM CPU/GPU + lọc cặp

**Files:**
- Modify: `manager_image/checkDuplicate3.py`: thêm code sau `read_generation_metadata`.
- Modify: `manager_image/test_checkDuplicate3.py`: thêm import và các class test, đặt trước khối `if __name__`.

**Interfaces:**
- Consumes: không dùng gì từ task trước. Đầu vào là mảng numpy và list token.
- Produces:
  - `hamming_matrix(bits: (N,64)) -> np.ndarray (N,N)`
  - `prompt_similarity_matrix(token_lists: list[list[str]]) -> tuple[np.ndarray (N,N), np.ndarray (N,) bool]`
  - `base_image_sim_matrix(p_hashes (N,64), d_hashes (N,64), colors (N,3), brightness (N,)) -> np.ndarray (N,N)`
  - `_box_mean7(a: np.ndarray (B,H,W)) -> np.ndarray (B,H-6,W-6)`
  - `ssim_pairs_cpu(gray_images (N,128,128), pairs (K,2), batch_size=SSIM_CPU_BATCH_SIZE) -> np.ndarray (K,) float64`
  - `ssim_pairs_gpu(gray_images (N,128,128), pairs (K,2), batch_size=SSIM_BATCH_SIZE) -> np.ndarray (K,) float64`: cần torch + CUDA.
  - `cuda_available() -> bool`
  - `find_duplicate_pairs(p_hashes, d_hashes, colors, brightness, gray_images, token_lists, threshold, img_weight, use_gpu: bool) -> np.ndarray (K,2) int64`

- [ ] **Step 1: Viết test lỗi**

Thêm các dòng sau vào đầu `test_checkDuplicate3.py`, ngay sau `import os`:

```python
import subprocess
import sys
from unittest.mock import patch

import numpy as np

try:
    import torch
except ImportError:
    torch = None
HAS_CUDA = torch is not None and torch.cuda.is_available()
```

Thêm các class sau trước `if __name__ == "__main__":`:

```python
def synthetic_arrays():
    """Images 0 and 1 are identical; image 2 differs in every feature."""
    gradient = np.tile(np.linspace(0, 255, 128, dtype=np.float32), (128, 1))
    noise = np.random.default_rng(0).uniform(0, 255, (128, 128)).astype(np.float32)
    p = np.zeros((3, 64), np.float32)
    p[2] = 1
    colors = np.array([[10, 10, 10], [10, 10, 10], [250, 250, 250]], np.float32)
    brightness = np.array([10, 10, 250], np.float32)
    gray = np.stack([gradient, gradient, noise])
    return p, p.copy(), colors, brightness, gray


class PromptSimilarityTest(unittest.TestCase):
    def test_cosine_and_has_prompt(self):
        sim, has = cd3.prompt_similarity_matrix([["a", "b"], ["b", "a"], ["c"], []])
        self.assertAlmostEqual(float(sim[0, 1]), 1.0, places=5)
        self.assertAlmostEqual(float(sim[0, 2]), 0.0, places=5)
        self.assertEqual(has.tolist(), [True, True, True, False])

    def test_all_empty(self):
        sim, has = cd3.prompt_similarity_matrix([[], []])
        self.assertEqual(has.tolist(), [False, False])
        self.assertEqual(sim.shape, (2, 2))


class ImageScoreTest(unittest.TestCase):
    def test_hamming_matrix(self):
        bits = np.array([[0, 0, 1, 1], [0, 1, 1, 0]], np.float32)
        self.assertEqual(cd3.hamming_matrix(bits).tolist(), [[0, 2], [2, 0]])

    def test_base_image_sim(self):
        p, d, colors, brightness, _ = synthetic_arrays()
        base = cd3.base_image_sim_matrix(p, d, colors, brightness)
        self.assertAlmostEqual(float(base[0, 1]), 0.70, places=4)
        self.assertLess(float(base[0, 2]), 0.05)

    def test_box_mean7_matches_naive_mean(self):
        a = np.random.default_rng(2).uniform(0, 255, (2, 10, 9))
        out = cd3._box_mean7(a)
        self.assertEqual(out.shape, (2, 4, 3))
        self.assertAlmostEqual(out[1, 2, 1], a[1, 2:9, 1:8].mean(), places=8)

    def test_ssim_pairs_cpu(self):
        *_, gray = synthetic_arrays()
        scores = cd3.ssim_pairs_cpu(gray, np.array([[0, 1], [0, 2]]), batch_size=1)
        self.assertAlmostEqual(float(scores[0]), 1.0, places=6)
        self.assertLess(float(scores[1]), 0.5)

    @unittest.skipUnless(HAS_CUDA, "CUDA not available")
    def test_ssim_gpu_matches_cpu(self):
        *_, gray = synthetic_arrays()
        pairs = np.array([[0, 1], [0, 2], [1, 2]])
        cpu = cd3.ssim_pairs_cpu(gray, pairs)
        gpu = cd3.ssim_pairs_gpu(gray, pairs)
        self.assertLess(float(np.abs(cpu - gpu).max()), 1e-3)


class FindDuplicatePairsTest(unittest.TestCase):
    def test_image_only(self):
        p, d, colors, brightness, gray = synthetic_arrays()
        pairs = cd3.find_duplicate_pairs(p, d, colors, brightness, gray, [[], [], []], 0.9, 1.0, False)
        self.assertEqual(pairs.tolist(), [[0, 1]])

    def test_prompt_dominates_with_default_weight(self):
        # Same prompt, different pixels -> duplicate; same pixels, different prompt -> not.
        p, d, colors, brightness, gray = synthetic_arrays()
        tokens = [["cat"], ["dog"], ["cat"]]
        pairs = cd3.find_duplicate_pairs(p, d, colors, brightness, gray, tokens, 0.9, 0.1, False)
        self.assertEqual(pairs.tolist(), [[0, 2]])

    def test_fewer_than_two_images(self):
        p, d, colors, brightness, gray = synthetic_arrays()
        pairs = cd3.find_duplicate_pairs(p[:1], d[:1], colors[:1], brightness[:1], gray[:1], [[]], 0.9, 0.1, False)
        self.assertEqual(pairs.shape, (0, 2))

    def test_cpu_path_without_torch(self):
        p, d, colors, brightness, gray = synthetic_arrays()
        with patch.object(cd3, "torch", None), patch.object(cd3, "F", None):
            self.assertFalse(cd3.cuda_available())
            pairs = cd3.find_duplicate_pairs(p, d, colors, brightness, gray, [[], [], []], 0.9, 1.0, False)
        self.assertEqual(pairs.tolist(), [[0, 1]])

    def test_module_imports_when_torch_is_missing(self):
        code = "import sys; sys.modules['torch'] = None; import checkDuplicate3 as m; print(m.torch is None)"
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=os.path.dirname(os.path.abspath(cd3.__file__)),
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "True")

    @unittest.skipUnless(HAS_CUDA, "CUDA not available")
    def test_gpu_matches_cpu_pairs(self):
        p, d, colors, brightness, gray = synthetic_arrays()
        tokens = [["cat"], ["dog"], ["cat"]]
        cpu = cd3.find_duplicate_pairs(p, d, colors, brightness, gray, tokens, 0.9, 0.1, False)
        gpu = cd3.find_duplicate_pairs(p, d, colors, brightness, gray, tokens, 0.9, 0.1, True)
        self.assertEqual(cpu.tolist(), gpu.tolist())
```

- [ ] **Step 2: Chạy test để thấy lỗi**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: các test mới lỗi `AttributeError: ... 'prompt_similarity_matrix'`, tương tự cho các hàm khác. Riêng `test_module_imports_when_torch_is_missing` có thể pass ngay vì import torch đã nằm trong `try` từ Task 1. Điều đó vẫn đúng.

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào `checkDuplicate3.py`, ngay sau `read_generation_metadata`:

```python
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
```

- [ ] **Step 4: Chạy test để thấy pass**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: tất cả OK. Máy có RTX 3050 nên 2 test CUDA sẽ chạy thật, không bị skip.

- [ ] **Step 5: Commit**

```bash
git add manager_image/checkDuplicate3.py manager_image/test_checkDuplicate3.py
git commit -m "Score duplicate pairs with numpy matrices and CPU/GPU SSIM"
```

---

### Task 4: Đọc ảnh song song, gom nhóm, CLI `main`

**Files:**
- Modify: `manager_image/checkDuplicate3.py`: thêm code sau `find_duplicate_pairs` cho đến cuối file.
- Modify: `manager_image/test_checkDuplicate3.py`: thêm import và các class test, đặt trước khối `if __name__`.

**Interfaces:**
- Consumes: `read_generation_metadata`, `normalize_prompt`, `find_duplicate_pairs`, `cuda_available`.
- Produces:
  - `load_record(path: str) -> dict | None`, dict có các key `path`, `phash (64,)`, `dhash (64,)`, `color (3-tuple)`, `brightness`, `gray (128,128) uint8`, `meta`.
  - `load_records(paths, workers=None) -> list[dict]`
  - `detect_groups(records, threshold, img_weight, use_gpu) -> list[list[str]]`
  - `describe_meta(meta) -> str`
  - `choose_processing_device() -> bool`: trả về True nếu dùng GPU.
  - `main()`

- [ ] **Step 1: Viết test lỗi**

Thêm các dòng sau vào đầu `test_checkDuplicate3.py`, ngay sau `import os`:

```python
import shutil
import tempfile
```

Thêm các class sau trước `if __name__ == "__main__":`:

```python
def structured_image():
    img = Image.new("RGB", (256, 256), (30, 60, 90))
    for x in range(256):
        for y in range(0, 256, 4):
            img.putpixel((x, y), (x, 255 - x, 128))
    for x in range(60, 180):
        for y in range(80, 160):
            img.putpixel((x, y), (250, 250, 20))
    return img


class LoadAndGroupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_load_record_reads_metadata_once(self):
        path = os.path.join(self.tmp, "a.png")
        info = PngInfo()
        info.add_text("parameters", SD_TEXT)
        structured_image().save(path, pnginfo=info)
        record = cd3.load_record(path)
        self.assertEqual(record["meta"]["format"], "A1111")
        self.assertEqual(record["phash"].shape, (64,))
        self.assertEqual(record["gray"].shape, (128, 128))

    def test_load_record_bad_file_returns_none(self):
        path = os.path.join(self.tmp, "bad.png")
        with open(path, "wb") as fh:
            fh.write(b"not an image")
        self.assertIsNone(cd3.load_record(path))

    def test_detect_groups_finds_copy(self):
        a = os.path.join(self.tmp, "a.png")
        b = os.path.join(self.tmp, "b.png")
        c = os.path.join(self.tmp, "c.png")
        structured_image().save(a)
        shutil.copy(a, b)
        noise = np.random.default_rng(1).integers(0, 255, (256, 256, 3), dtype=np.uint8)
        Image.fromarray(noise).save(c)
        records = cd3.load_records([a, b, c], workers=2)
        groups = cd3.detect_groups(records, 0.9, 1.0, False)
        self.assertEqual([sorted(g) for g in groups], [sorted([a, b])])


class CliHelpersTest(unittest.TestCase):
    def test_describe_meta(self):
        self.assertEqual(cd3.describe_meta(None), "[No Metadata]")
        self.assertEqual(
            cd3.describe_meta({"format": "ComfyUI", "positive": "", "negative": ""}),
            "[ComfyUI] (prompt not recoverable)",
        )
        text = cd3.describe_meta({"format": "A1111", "positive": "a  cat\n" + "x" * 200, "negative": ""})
        self.assertTrue(text.startswith("[A1111] a cat x"))
        self.assertEqual(len(text), len("[A1111] ") + 80)

    def test_choose_device_without_torch_does_not_prompt(self):
        with patch.object(cd3, "torch", None), patch("builtins.input", side_effect=AssertionError("prompted")):
            self.assertFalse(cd3.choose_processing_device())
```

- [ ] **Step 2: Chạy test để thấy lỗi**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: các test mới lỗi `AttributeError: ... 'load_record'`, tương tự cho các hàm khác.

- [ ] **Step 3: Viết code tối thiểu**

Thêm vào cuối `checkDuplicate3.py`:

```python
class UnionFind:
    """Union-Find data structure to group duplicates into connected components."""

    def __init__(self, elements):
        self.parent = {el: el for el in elements}

    def find(self, el):
        root = el
        while self.parent[root] != root:
            root = self.parent[root]
        while el != root:
            self.parent[el], el = root, self.parent[el]
        return root

    def union(self, el1, el2):
        root1, root2 = self.find(el1), self.find(el2)
        if root1 != root2:
            self.parent[root1] = root2


def load_record(path):
    """Open the image once: hashes, color, brightness, 128x128 gray and generation metadata."""
    try:
        with Image.open(path) as img:
            meta = read_generation_metadata(img)
            gray = img.convert("L")
            phash_val = imagehash.phash(gray)
            dhash_val = imagehash.dhash(gray)
            avg_color = img.convert("RGB").resize((1, 1)).getpixel((0, 0))
            avg_brightness = gray.resize((1, 1)).getpixel((0, 0))
            gray_small = np.asarray(gray.resize(SSIM_SIZE), dtype=np.uint8)
    except Exception as e:
        print(f"Warning: Could not read {path}: {e}")
        return None
    return {
        "path": path,
        "phash": phash_val.hash.flatten(),
        "dhash": dhash_val.hash.flatten(),
        "color": avg_color,
        "brightness": avg_brightness,
        "gray": gray_small,
        "meta": meta,
    }


def load_records(paths, workers=None):
    """Read images in parallel threads (PIL releases the GIL while decoding)."""
    workers = workers or os.cpu_count() or 4
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(tqdm(pool.map(load_record, paths), total=len(paths), desc="read images"))
    return [r for r in results if r is not None]


def detect_groups(records, threshold, img_weight, use_gpu):
    """Return groups (lists of paths, size > 1) of duplicate images."""
    if len(records) < 2:
        return []
    pairs = find_duplicate_pairs(
        np.stack([r["phash"] for r in records]).astype(np.float32),
        np.stack([r["dhash"] for r in records]).astype(np.float32),
        np.array([r["color"] for r in records], dtype=np.float32),
        np.array([r["brightness"] for r in records], dtype=np.float32),
        np.stack([r["gray"] for r in records]),
        [normalize_prompt(r["meta"]["positive"]) if r["meta"] else [] for r in records],
        threshold,
        img_weight,
        use_gpu,
    )
    uf = UnionFind(range(len(records)))
    for i, j in pairs:
        uf.union(int(i), int(j))
    groups = defaultdict(list)
    for idx, record in enumerate(records):
        groups[uf.find(idx)].append(record["path"])
    return [paths for paths in groups.values() if len(paths) > 1]


def describe_meta(meta):
    if not meta:
        return "[No Metadata]"
    snippet = " ".join(meta["positive"].split())[:80]
    return f"[{meta['format']}] {snippet or '(prompt not recoverable)'}"


def scan_directory(folder_path):
    """Recursively scan a directory for image files."""
    image_files = []
    for root, _, files in os.walk(folder_path):
        for file in files:
            if os.path.splitext(file)[1].lower() in IMAGE_EXTENSIONS:
                image_files.append(os.path.normpath(os.path.join(root, file)))
    return image_files


def move_duplicate_groups(folder_path, duplicate_groups):
    """Move duplicate files into duplicate_groups/Group_N folders."""
    groups_dir = os.path.join(folder_path, "duplicate_groups")
    os.makedirs(groups_dir, exist_ok=True)
    print(f"\nMoving duplicate files into group folders inside: {groups_dir}...")

    for group_idx, paths in enumerate(duplicate_groups, start=1):
        group_dir = os.path.join(groups_dir, f"Group_{group_idx}")
        os.makedirs(group_dir, exist_ok=True)
        for path in paths:
            try:
                filename = os.path.basename(path)
                dest_path = os.path.join(group_dir, filename)
                base, ext = os.path.splitext(filename)
                counter = 1
                while os.path.exists(dest_path):
                    dest_path = os.path.join(group_dir, f"{base}_{counter}{ext}")
                    counter += 1
                shutil.move(path, dest_path)
                print(f"  Moved: {path} -> {dest_path}")
            except Exception as e:
                print(f"  Error moving {path}: {e}")

    print("\nAll duplicate files have been organized successfully.")


def choose_processing_device():
    """Return True to run SSIM on the GPU. Never prompts when torch or CUDA is missing."""
    if torch is None:
        print("GPU check: PyTorch is not installed. Using CPU (numpy).")
        return False
    if not cuda_available():
        print("GPU check: No CUDA-capable GPU detected by PyTorch. Using CPU (numpy).")
        return False
    print(f"GPU detected: {torch.cuda.get_device_name(0)}")
    while True:
        choice = input("Choose processing device: [G]PU or [C]PU (default GPU): ").strip().lower()
        if choice in ("", "g", "gpu"):
            print("Using GPU for SSIM.")
            return True
        if choice in ("c", "cpu"):
            print("Using CPU (numpy).")
            return False
        print("Invalid choice. Enter G for GPU or C for CPU.")


def ask_folder():
    while True:
        folder_path = input("Enter the path of the folder to scan: ").strip().strip('"')
        if not folder_path:
            print("Folder path cannot be empty.")
        elif not os.path.isdir(folder_path):
            print(f"Error: '{folder_path}' is not a valid directory.")
        else:
            return folder_path


def ask_float(prompt, default):
    raw = input(prompt).strip()
    if raw == "":
        return default
    try:
        value = float(raw)
        if 0.0 <= value <= 1.0:
            return value
    except ValueError:
        pass
    print(f"Invalid input. Using default {default}.")
    return default


def print_results(folder_path, groups, meta_by_path):
    print("\n" + "=" * 50)
    print("RESULTS:")
    print("=" * 50)
    if not groups:
        print("No duplicate files found.")
        print(f"Folder scanned: {os.path.abspath(folder_path)}")
        return
    total = 0
    for group_idx, paths in enumerate(groups, start=1):
        print(f"\nGroup {group_idx}:")
        for path in paths:
            print(f"  - {path} {describe_meta(meta_by_path[path])}")
        total += len(paths)
    print("\n" + "-" * 50)
    print(f"Path of folder containing duplicate files: {os.path.abspath(folder_path)}")
    print(f"Number of duplicate groups found: {len(groups)}")
    print(f"Total duplicate files (including original copies): {total}")
    print(f"Number of redundant files (copies that can be deleted): {total - len(groups)}")
    print("=" * 50)


def main():
    print("=== Duplicate Image and Metadata Checker 3 ===")
    folder_path = ask_folder()
    threshold = ask_float("Enter similarity threshold (0.0 to 1.0, default 0.9): ", 0.9)
    img_weight = ask_float("Enter weight for image similarity (0.0 to 1.0, default 0.1): ", 0.1)
    print(f"Metadata similarity weight set to: {1.0 - img_weight:.2f}")
    use_gpu = choose_processing_device()

    image_files = scan_directory(folder_path)
    if not image_files:
        print("No image files found in the specified directory.")
        return
    print(f"Found {len(image_files)} image files.")

    t0 = time.perf_counter()
    records = load_records(image_files)
    print(f"[time] read images + metadata: {time.perf_counter() - t0:.2f}s ({len(records)} readable)")

    t0 = time.perf_counter()
    groups = detect_groups(records, threshold, img_weight, use_gpu)
    print(f"[time] compare + group: {time.perf_counter() - t0:.2f}s")

    print_results(folder_path, groups, {r["path"]: r["meta"] for r in records})
    if groups:
        move_duplicate_groups(folder_path, groups)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped by user.")
        sys.exit(1)
```

- [ ] **Step 4: Chạy test để thấy pass**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: tất cả OK.

- [ ] **Step 5: Commit**

```bash
git add manager_image/checkDuplicate3.py manager_image/test_checkDuplicate3.py
git commit -m "Add parallel loading, grouping and CLI to checkDuplicate3"
```

---

### Task 5: Đo trên dữ liệu thật (chỉ đọc) + file manual test

**Files:**
- Create: `C:\Users\USER\AppData\Local\Temp\claude\6bbf22bb5fdb3dd6\265e3e46-f07c-41a7-b9ad-e0ac630a8f7d\scratchpad\bench_dup3.py` (script nháp, không commit)
- Create: `docs/20261130_manual_test_checkDuplicate3.html`

**Interfaces:**
- Consumes: `scan_directory`, `load_records`, `detect_groups`, `normalize_prompt`, `prompt_similarity_matrix`, `cuda_available`.

Script benchmark **không** gọi `main`, nên không move file nào của người dùng.

- [ ] **Step 1: Viết script benchmark**

```python
import sys
import time

sys.path.insert(0, r"D:\001_PersonalProject\PersonalTools\manager_image")
import checkDuplicate3 as cd3

FOLDERS = [r"H:\00_Inbox\Krea2_2026_11_21_2", r"H:\004_Learn\stablediff\ZImage_2026_09_18"]

for folder in FOLDERS:
    print("=" * 80, "\n", folder)
    t0 = time.perf_counter()
    records = cd3.load_records(cd3.scan_directory(folder))
    print(f"read: {time.perf_counter() - t0:.2f}s, {len(records)} images")
    formats = {}
    for r in records:
        key = r["meta"]["format"] if r["meta"] else "None"
        formats[key] = formats.get(key, 0) + 1
    print("formats:", formats)

    tokens = [cd3.normalize_prompt(r["meta"]["positive"]) if r["meta"] else [] for r in records]
    sim, _ = cd3.prompt_similarity_matrix(tokens)
    distinct = sorted(
        (float(sim[i, j]) for i in range(len(tokens)) for j in range(i + 1, len(tokens)) if tokens[i] != tokens[j]),
        reverse=True,
    )
    print("top prompt_sim among DIFFERENT prompts:", [round(s, 3) for s in distinct[:10]])

    for use_gpu in ([True, False] if cd3.cuda_available() else [False]):
        t0 = time.perf_counter()
        groups = cd3.detect_groups(records, 0.9, 0.1, use_gpu)
        print(f"use_gpu={use_gpu}: {time.perf_counter() - t0:.2f}s, groups={sorted(len(g) for g in groups)}")
```

- [ ] **Step 2: Chạy benchmark**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; $env:PYTHONIOENCODING="utf-8"; python -I C:\Users\USER\AppData\Local\Temp\claude\6bbf22bb5fdb3dd6\265e3e46-f07c-41a7-b9ad-e0ac630a8f7d\scratchpad\bench_dup3.py`

Expected:
- Krea2 in ra `formats: {'ComfyUI+A1111': 62}`. Tổng thời gian read + detect dưới 60 giây.
- `use_gpu=True` và `use_gpu=False` cho cùng danh sách kích thước nhóm.
- Không có nhóm nào chứa cả 62 ảnh.

**Dừng lại và báo cáo, không tự sửa công thức** nếu có giá trị nào trong `top prompt_sim among DIFFERENT prompts` ≥ 0.93. Với img_weight 0.1 và ngưỡng 0.9, mức đó đủ để hai ảnh khác prompt nhưng chung template bị gom chung. Đổi trọng số hay ngưỡng là quyết định của người dùng.

- [ ] **Step 3: Viết file manual test**

Tạo `docs/20261130_manual_test_checkDuplicate3.html`:

```html
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<title>Manual test — checkDuplicate3.py (2026-11-30)</title>
<style>
  body { font-family: Segoe UI, sans-serif; max-width: 1000px; margin: 2rem auto; line-height: 1.5; color: #222; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border: 1px solid #ccc; padding: .5rem; vertical-align: top; text-align: left; }
  th { background: #f2f2f2; }
  code { background: #f5f5f5; padding: 0 .25rem; }
  .warn { background: #fff4e0; border-left: 4px solid #f0a000; padding: .5rem 1rem; }
</style>
</head>
<body>
<h1>Manual test — <code>manager_image/checkDuplicate3.py</code></h1>
<p class="warn">Script <b>di chuyển file</b> vào <code>duplicate_groups</code>. Luôn chạy trên bản copy, không chạy trên folder gốc.</p>
<table>
<tr><th>#</th><th>Bước</th><th>File / vị trí</th><th>Kết quả mong đợi</th><th>Đạt?</th></tr>
<tr><td>1</td><td>Copy folder <code>H:\00_Inbox\Krea2_2026_11_21_2</code> thành <code>H:\00_Inbox\_test_dup3_krea2</code>.</td><td>Explorer</td><td>Folder mới có 62 file PNG.</td><td></td></tr>
<tr><td>2</td><td>Mở PowerShell, chạy <code>python D:\001_PersonalProject\PersonalTools\manager_image\checkDuplicate3.py</code>.</td><td><code>checkDuplicate3.py</code>, hàm <code>main</code></td><td>Hiện dòng <code>=== Duplicate Image and Metadata Checker 3 ===</code> và hỏi đường dẫn folder.</td><td></td></tr>
<tr><td>3</td><td>Nhập <code>H:\00_Inbox\_test_dup3_krea2</code>, Enter 2 lần (ngưỡng 0.9, img_weight 0.1), chọn <code>G</code>.</td><td>Các câu hỏi trong <code>main</code></td><td>Hiện <code>GPU detected: NVIDIA GeForce RTX 3050 Laptop GPU</code>, <code>Using GPU for SSIM.</code> và thanh tiến độ <code>read images</code>.</td><td></td></tr>
<tr><td>4</td><td>Xem các dòng bắt đầu bằng <code>[time]</code>.</td><td>Output terminal</td><td><code>read images</code> + <code>compare + group</code> tổng dưới 60 giây (v2 mất khoảng 45–85 phút).</td><td></td></tr>
<tr><td>5</td><td>Xem phần <code>RESULTS</code>.</td><td>Output terminal, hàm <code>print_results</code></td><td>Mỗi file có tag <code>[ComfyUI+A1111]</code> và đầu prompt <code>Aust1n. A 25yo young dude man.</code>. Không có nhóm nào chứa cả 62 ảnh.</td><td></td></tr>
<tr><td>6</td><td>Mở <code>H:\00_Inbox\_test_dup3_krea2\duplicate_groups</code>, xem từng <code>Group_N</code>.</td><td>Explorer</td><td>Ảnh trong cùng nhóm là trùng thật: nhìn giống nhau hoặc có cùng prompt.</td><td></td></tr>
<tr><td>7</td><td>Xoá folder test, copy lại như bước 1, chạy lại bước 2–3 nhưng chọn <code>C</code>.</td><td><code>main</code></td><td>Hiện <code>Using CPU (numpy).</code>. Số nhóm và số file trùng bằng đúng lần chạy GPU.</td><td></td></tr>
<tr><td>8</td><td>Chạy <code>python -c "import sys; sys.modules['torch'] = None; sys.argv=['x']; import runpy; runpy.run_path(r'D:\001_PersonalProject\PersonalTools\manager_image\checkDuplicate3.py', run_name='__main__')"</code> trên bản copy mới của folder Krea2 (giả lập máy chưa cài torch).</td><td><code>checkDuplicate3.py</code>, hàm <code>choose_processing_device</code></td><td>Không hỏi GPU/CPU. Hiện <code>GPU check: PyTorch is not installed. Using CPU (numpy).</code>. Kết quả giống bước 7.</td><td></td></tr>
<tr><td>9</td><td>Copy <code>H:\90_Archive\91_Generate_Image_Video\00060-20260102123420_66e3c1cf0a_2677294275.png</code> 2 lần, đặt tên khác nhau, vào folder mới <code>H:\00_Inbox\_test_dup3_sd</code>. Chạy script với folder đó.</td><td><code>H:\00_Inbox\_test_dup3_sd</code></td><td>1 nhóm gồm 2 file, tag <code>[A1111]</code>, prompt bắt đầu bằng <code>&lt;lora:leon_hart_style_r1:0.8&gt;</code>.</td><td></td></tr>
<tr><td>10</td><td>Chạy unit test: <code>cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v</code>.</td><td><code>test_checkDuplicate3.py</code></td><td>Tất cả OK. <code>RealSampleTest</code> và 2 test CUDA chạy thật, không bị skip.</td><td></td></tr>
<tr><td>11</td><td>Xoá các folder <code>_test_dup3_*</code>.</td><td>Explorer</td><td>Không còn file test.</td><td></td></tr>
</table>
</body>
</html>
```

- [ ] **Step 4: Chạy toàn bộ test lần cuối**

Run: `cd D:\001_PersonalProject\PersonalTools\manager_image; python -m unittest test_checkDuplicate3 -v`
Expected: tất cả OK.

- [ ] **Step 5: Commit**

```bash
git add docs/20261130_manual_test_checkDuplicate3.html
git commit -m "Add manual test steps for checkDuplicate3"
```
