import unittest

from simulator import ZeroCalibrationSimulator


class ZeroCalibrationSimulatorTests(unittest.TestCase):
    def make_ready_simulator(self) -> ZeroCalibrationSimulator:
        sim = ZeroCalibrationSimulator(seed=5700)
        sim.set_controls(
            {
                "warmup_minutes": 25,
                "downstream_valve_closed": True,
                "upstream_valve_closed": True,
                "vibration_pct": 5,
                "emi_pct": 3,
                "temperature_drift_pct": 5,
                "valve_leak_pct": 0,
                "high_severity_alert": False,
                "low_severity_alert": False,
                "sensor_filled": True,
                "zero_time_sec": 10,
            }
        )
        sim.fast_forward(12)
        return sim

    def test_smart_zero_requires_stable_blocked_in_conditions(self):
        sim = ZeroCalibrationSimulator(seed=5700)
        result = sim.trigger_action("run_smart_zero")
        self.assertFalse(result["smart_zero_verified"])
        self.assertEqual(result["calibration"]["status"], "blocked")

    def test_smart_zero_passes_when_prerequisites_are_met(self):
        sim = self.make_ready_simulator()
        result = sim.trigger_action("run_smart_zero")
        self.assertTrue(result["smart_zero_verified"])
        self.assertEqual(result["calibration"]["status"], "verified")

    def test_zero_calibration_updates_applied_zero(self):
        sim = self.make_ready_simulator()
        sim.trigger_action("run_smart_zero")
        before = sim.snapshot()["zero_offsets"]["applied"]
        sim.trigger_action("start_zero")
        sim.fast_forward(12)
        after = sim.snapshot()
        self.assertEqual(after["calibration"]["status"], "success")
        self.assertNotEqual(before, after["zero_offsets"]["applied"])

    def test_restore_previous_zero_not_supported_on_field_communicator(self):
        sim = self.make_ready_simulator()
        sim.set_controls({"control_interface": "Field Communicator"})
        result = sim.trigger_action("restore_previous_zero")
        self.assertEqual(result["calibration"]["status"], "unsupported")
        self.assertIn("not supported", result["calibration"]["message"].lower())


if __name__ == "__main__":
    unittest.main()
