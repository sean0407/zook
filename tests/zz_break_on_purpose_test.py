import unittest


class BreakTest(unittest.TestCase):
    def test_fails_on_purpose(self):
        self.fail('on purpose: GitHub must refuse this')
