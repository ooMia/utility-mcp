import unittest
import os
import sqlite3
import tempfile
from backend.monitoring_store import MonitoringStore, apply_readings, THRESHOLDS
class ObservationRules(unittest.TestCase):
    def test_threshold_and_delay_and_recovery(self):
        state, values, events = {}, [], []
        for t, cpu in [(100, 85), (105, 85.1), (110, 30)]:
            apply_readings(state, 'win-build', t, {'cpu': cpu, 'disk': 15, 'memory': 50}, values, events)
        self.assertEqual([e[4] for e in events], ['abnormal', 'normal'])
        self.assertEqual(events[-1][-1], 105)
        apply_readings(state, 'win-build', 125, None, values, events)
        self.assertEqual(state[('win-build', 'cpu')]['status'], 'normal')
        apply_readings(state, 'win-build', 126, None, values, events)
        cpu = state[('win-build', 'cpu')]
        self.assertEqual((cpu['status'], cpu['last_seen'], cpu['value']), ('delayed', 110, 30))
        apply_readings(state, 'win-build', 130, {'cpu': 30, 'disk': 15, 'memory': 50}, values, events)
        self.assertEqual(state[('win-build', 'cpu')]['status'], 'normal')
        self.assertEqual(events[-1][2:5], ('disk', 'delayed', 'normal'))
    def test_restart_preserves_history_and_never_seeds_local_samples(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'observations.db')
            def connect():
                conn = sqlite3.connect(path)
                conn.row_factory = sqlite3.Row
                return conn
            now = 1800000000
            store = MonitoringStore(connect)
            store.initialize(now)
            self.assertEqual(store.history(1440, 'local-server'), [])
            true_sample = ({'cpu': 21, 'disk': 34, 'memory': 48}, [], [])
            store.record_cycle(now, true_sample)
            before = store.overview()
            self.assertEqual(len(before['devices']), 6)
            fresh = MonitoringStore(connect)
            fresh.initialize(now + 5)
            self.assertEqual(fresh.overview(), before)
            self.assertEqual(len(fresh.history(60, 'local-server')), 1)
            self.assertIsNone(fresh.device('local-server', 60)['performance'])
            fresh.record_cycle(now + 30, true_sample)
            self.assertTrue(any(e['previousStatus'] == 'delayed' for e in fresh.events('local-server', 30, 0)))
            # Prior event ids must still be present after collecting again.
            existing_ids = {e['id'] for e in fresh.events(None, 200, 0)}
            self.assertTrue(all(e['id'] in existing_ids for e in before['events']))
            for device in fresh.overview()['devices']:
                for r in THRESHOLDS:
                    self.assertEqual(device['metrics'][r]['value'], device[r])
            self.assertLessEqual(len(fresh.history(1440, None)), 180)
if __name__ == '__main__':
    unittest.main()
