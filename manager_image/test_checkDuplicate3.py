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
