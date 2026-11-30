import unittest
import io
import json
import os

from PIL import Image
from PIL.PngImagePlugin import PngInfo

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


if __name__ == "__main__":
    unittest.main()
