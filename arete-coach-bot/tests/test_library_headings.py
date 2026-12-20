import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coachbot.library import chapter_in, heading_rx

SECTION = r"^[ \t]*SECTION[ \t]+(\d{1,2})[ \t]*[:.]?[ \t]*\n?[ \t]*([^\n]{0,60})$"


class HeadingTests(unittest.TestCase):
    def test_default_chapters_unchanged(self):
        self.assertEqual(chapter_in("CHAPTER 2: Energy Systems\ntext"), (2, "פרק 2: Energy Systems"))

    def test_section_title_on_next_line(self):
        rx, label = heading_rx({"chapter_regex": SECTION, "chapter_label": "סעיף"})
        self.assertEqual(chapter_in("SECTION 2:\nFIGHT CAMP PLANNING\nBody", 1, rx, label), (2, "סעיף 2: FIGHT CAMP PLANNING"))
        self.assertEqual(chapter_in("SECTION 49: SAMPLE HEADING: \nSECOND LINE", 48, rx, label),
                         (49, "סעיף 49: SAMPLE HEADING"))

    def test_sections_only_move_forward(self):
        rx, label = heading_rx({"chapter_regex": SECTION, "chapter_label": "סעיף"})
        self.assertIsNone(chapter_in("SECTION 3: EARLIER\n", 10, rx, label))

    def test_ocr_divider_keeps_number_drops_noise(self):
        rx, label = heading_rx({"chapter_regex": SECTION, "chapter_label": "סעיף"})
        self.assertEqual(chapter_in("SECTION 5\n= LOGO", 4, rx, label), (5, "סעיף 5"))
        self.assertEqual(chapter_in("SECTION 6", 5, rx, label), (6, "סעיף 6"))


if __name__ == "__main__":
    unittest.main()
