import unittest

from backend.availability import classify, result


class Classification(unittest.TestCase):
    def test_age(self):
        for status in ["normal", "responding", "unknown", "abnormal"]:
            row = result("a", status, "example", 100, 2)
            self.assertEqual(classify(row, 145, 45)["status"], status)
            for now in [146, 99]:
                stale = classify(row, now, 45)
                self.assertEqual(
                    (stale["status"], stale["previous_status"]), ("delayed", status)
                )
        self.assertEqual(classify(None, 100, 45)["status"], "unknown")
