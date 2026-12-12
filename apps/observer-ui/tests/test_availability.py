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


class FirstReading(unittest.TestCase):
    def test_stationary_cpu_counter_gets_one_retry(self):
        from unittest.mock import patch
        from backend.local_observer import LocalCollector

        for second, expected in [((110, 44), 60.0), ((100, 40), None)]:
            with (
                patch(
                    "backend.local_observer.cpu_counters",
                    side_effect=[(100, 40), (100, 40), second],
                ),
                patch("backend.local_observer.time.sleep") as pause,
                patch.object(LocalCollector, "get_processes", return_value=[]),
                patch.object(LocalCollector, "get_logs", return_value=[]),
            ):
                readings, _, _ = LocalCollector().collect(100)
                self.assertEqual(readings["cpu"], expected)
                pause.assert_called_once()
