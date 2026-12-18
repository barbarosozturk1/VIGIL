import unittest

from src.behavior import Window, demo_cases


class RuleTests(unittest.TestCase):
        def setUp(self):
            self.window = Window()

        def many(self, n, kind="modified", first=0):
            return [a for i in range(n)
                    for a in [self.window.add(first + i / 10, kind, str(i) + ".txt")] if a]

        def test_repeat(self):
            for i in range(300):
                self.assertIsNone(self.window.add(i / 100, "modified", "a.txt"))
            self.assertEqual(self.window.counts(3)["modified"], 1)

        def test_threshold_and_no_flood(self):
            self.assertEqual(self.many(9), [])
            item = self.window.add(1, "modified", "ten.txt")
            self.assertEqual((item["level"], len(item["paths"])), ("MEDIUM", 10))
            self.assertIsNone(self.window.add(2, "modified", "eleven.txt"))

        def test_exact_boundary(self):
            self.many(9)
            self.assertIsNone(self.window.add(10, "modified", "ten.txt"))

        def test_latest_write_refreshes_path(self):
            self.many(9)
            self.window.add(5, "modified", "0.txt")
            self.assertIsNotNone(self.window.add(10, "modified", "ten.txt"))

        def test_rearm(self):
            self.assertEqual(len(self.many(10)), 1)
            self.assertEqual(len(self.many(10, first=20)), 1)

        def test_removal(self):
            self.assertEqual(self.many(24, "deleted"), [])
            self.assertEqual(self.window.add(3, "deleted", "25.txt")["level"], "HIGH")

        def test_extension_pair(self):
            self.many(10)
            for i in reversed(range(10)):
                result = self.window.add(2, "moved", str(i) + ".txt", str(i) + ".log")
            self.assertEqual(result["level"], "CRITICAL")
            self.assertEqual(self.window.counts(10)["renamed"], 9)

        def test_ignored_events(self):
            for kind in ("created", "opened", "alert", "verified", "closed"):
                self.assertFalse(self.many(50, kind))
            self.assertEqual(sum(self.window.counts(6).values()), 0)

        def test_rename_alone_is_insufficient(self):
            self.window.add(0, "modified", "a.txt")
            self.window.add(1, "moved", "a.txt", "b.TXT")
            self.window.add(2, "moved", "x.txt", "x.log")
            self.window.add(10, "moved", "a.txt", "a.log")
            self.assertEqual(self.window.counts(10)["renamed"], 0)

        def test_same_group_escalates(self):
            initial = self.many(10)[0]
            for i in reversed(range(10)):
                final = self.window.add(2, "moved", str(i) + ".txt", str(i) + ".log")
            self.assertEqual(final["key"], initial["key"])
            self.assertEqual(final["previous"]["level"], "MEDIUM")
            self.assertEqual(final["level"], "CRITICAL")
            self.assertEqual(set(final["previous"]["paths"]), set(initial["paths"]))

        def test_unrelated_paths_keep_separate_ids(self):
            first = self.many(10)[0]
            for i in range(10):
                path = "other/" + str(i)
                self.window.add(2 + i * 0.2, "modified", path + ".txt")
                second = self.window.add(2.1 + i * 0.2, "moved", path + ".txt", path + ".log")
            self.assertNotEqual(first["key"], second["key"])
            self.assertIsNone(second["previous"])

        def test_separate_windows_do_not_merge(self):
            first = self.many(10)[0]
            second = self.many(10, first=20)[0]
            self.assertNotEqual(first["key"], second["key"])

        def test_demo(self):
            self.assertEqual([len(c["alerts"]) for c in demo_cases()], [0, 1, 0, 1, 1])
