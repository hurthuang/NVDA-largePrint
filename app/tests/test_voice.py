# 中英文分開用不同語音：python tests/test_voice.py

import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from voice import mixed  # noqa: E402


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
		self.assertEqual(english("我有 my cat & dog 很好"), ["my cat & dog"])
		self.assertEqual(english("打開 Windows 11 的 Word，再存成 MP3。"), ["Windows", "Word", "MP3"])
		self.assertEqual(english("他說 I don't know. OK? 然後 <b> 走"), ["I don't know. OK", "b"])


if __name__ == "__main__":
	unittest.main()
