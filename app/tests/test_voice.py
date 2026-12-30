# 中英文分開用不同語音：python tests/test_voice.py

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voice import mixed, parts  # noqa: E402


def english(text):
	xml, where = mixed(text, "Zira")
	if xml is None:
		return []
	root = ET.fromstring("<x>" + xml + "</x>")
	assert "".join(root.itertext()) == text
	assert len(where) == len(xml) and where == sorted(where)
	for m in re.finditer("[\u4e00-\u9fff]", xml):
		assert text[where[m.start()]] == m.group(0)
	return ["".join(v.itertext()) for v in root]


class Mixed(unittest.TestCase):
	def test_split(self):
		self.assertEqual(english("我們去公園，3 點見"), [])
		self.assertEqual(english("15"), [])
		self.assertEqual(english("a"), ["a"])
		self.assertEqual(english("I am 15."), ["I am 15."])
		self.assertEqual(english("Room 101"), ["Room 101"])
		self.assertEqual(english("(A) 15000"), ["A"])
		self.assertEqual(english("(A) 3 (B) 15"), ["A", "B"])
		self.assertEqual(english("MP3"), ["MP3"])
		self.assertEqual(english("答案是 (A) 3 (B) 15 (C) A4"), ["A", "B", "C", "A4"])
		self.assertEqual(english("我有 my cat & dog 很好"), ["my cat & dog"])
		self.assertEqual(english("打開 Windows 11 的 Word，再存成 MP3。"), ["Windows", "Word", "MP3"])
		self.assertEqual(english("他說 I don't know. OK? 然後 <b> 走"), ["I don't know. OK", "b"])

	def test_parts(self):
		for text in ("打開 Windows 11 的 Word，再存成 MP3。", "I am 15.", "我們去公園", "Word", "「OK」", "", "，。"):
			got = parts(text)
			self.assertEqual("".join(text[a:b] for _e, a, b in got), text)
		self.assertEqual([(e, "打開 Word。"[a:b]) for e, a, b in parts("打開 Word。")], [(False, "打開 "), (True, "Word。")])


if __name__ == "__main__":
	unittest.main()
