import unittest

from backend.monitoring_store import apply_readings


class ObservationRules(unittest.TestCase):
    def test_threshold_and_delay_and_recovery(self):
        state, values, events = {}, [], []
        for t, cpu in [(100, 85), (105, 85.1), (110, 30)]:
            apply_readings(
                state,
                "win-build",
                t,
                {"cpu": cpu, "disk": 15, "memory": 50},
                values,
                events,
            )
        self.assertEqual([e[4] for e in events], ["abnormal", "normal"])
        self.assertEqual(events[-1][-1], 105)
        apply_readings(state, "win-build", 290, None, values, events)
        self.assertEqual(state[("win-build", "cpu")]["status"], "normal")
        apply_readings(state, "win-build", 291, None, values, events)
        cpu = state[("win-build", "cpu")]
        self.assertEqual(
            (cpu["status"], cpu["last_seen"], cpu["value"]), ("delayed", 110, 30)
        )
        apply_readings(
            state,
            "win-build",
            295,
            {"cpu": 30, "disk": 15, "memory": 50},
            values,
            events,
        )
        self.assertEqual(state[("win-build", "cpu")]["status"], "normal")
        self.assertEqual(events[-1][2:5], ("disk", "delayed", "normal"))


class UsageTests(unittest.TestCase):
    def test_usage_only_on_demand(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from backend import main
        from fastapi import HTTPException, Response

        with tempfile.TemporaryDirectory() as folder:
            store = main.MonitoringStore(Path(folder) / "observer.db", {})
            store.initialize()
            with (
                patch.object(main, "monitor", store),
                patch.object(
                    main,
                    "read_usage",
                    side_effect=main.UsageUnavailable("query_failed"),
                ) as usage,
            ):
                overview = main.get_overview(Response())
                main.get_events(Response(), 20, 0)
                main.get_history(Response(), 60)
                usage.assert_not_called()
                with self.assertRaises(HTTPException) as error:
                    main.get_mcp_usage(Response())
                self.assertEqual(error.exception.status_code, 503)
                usage.assert_called_once()
                self.assertFalse(overview["observer"]["configured"])
