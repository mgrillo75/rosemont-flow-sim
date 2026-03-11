from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import random
import statistics
import threading
import time
from typing import Any


ZERO_PATHS = {
    "Display": "Menu > Service Tools > Verification & Calibration > Meter Zero > Zero Calibration",
    "ProLink III": "Device Tools > Calibration > Smart Zero Verification and Calibration > Calibrate Zero",
    "Field Communicator": "Service Tools > Maintenance > Calibration > Zero Calibration > Perform Auto Zero",
}

RESTORE_PREVIOUS_PATHS = {
    "Display": "Service Tools > Meter Zero > Restore Zero > Restore Previous Zero",
    "ProLink III": "Device Tools > Calibration > Smart Zero Verification and Calibration > Restore Previous Zero",
}

RESTORE_FACTORY_PATHS = {
    "Display": "Service Tools > Meter Zero > Restore Zero > Restore Factory Zero",
    "ProLink III": "Device Tools > Calibration > Smart Zero Verification and Calibration > Restore Factory Zero",
    "Field Communicator": "Service Tools > Maintenance > Calibration > Zero Calibration > Restore Factory Zero",
}

VALID_INTERFACES = tuple(ZERO_PATHS.keys())


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def rounded(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


@dataclass
class CalibrationRun:
    interface: str
    duration_sec: int
    elapsed_sec: float = 0.0
    raw_samples: list[float] = field(default_factory=list)
    display_samples: list[float] = field(default_factory=list)
    flow_samples: list[float] = field(default_factory=list)


class ZeroCalibrationSimulator:
    def __init__(self, seed: int = 5700) -> None:
        self.seed = seed
        self._lock = threading.Lock()
        self._rng = random.Random(seed)
        self._load_defaults_locked()

    def _load_defaults_locked(self) -> None:
        self._rng.seed(self.seed)
        self.last_update = time.monotonic()
        self.sim_time_sec = 0.0
        self.history_accumulator = 0.0
        self.log: deque[dict[str, str]] = deque(maxlen=28)
        self.history: dict[str, deque[float]] = {
            "mass_flow": deque(maxlen=120),
            "live_zero": deque(maxlen=120),
            "drive_gain": deque(maxlen=120),
        }

        self.control_interface = "Display"
        self.warmup_minutes = 12.0
        self.sensor_filled = True
        self.downstream_valve_closed = False
        self.upstream_valve_closed = False
        self.regulator_bypass = False
        self.high_severity_alert = False
        self.low_severity_alert = False
        self.vibration_pct = 18.0
        self.emi_pct = 10.0
        self.temperature_drift_pct = 12.0
        self.valve_leak_pct = 4.0
        self.ambient_temp_f = 73.0
        self.zero_time_sec = 20

        self.smart_zero_verified = False
        self.calibration_run: CalibrationRun | None = None
        self.calibration_status = "idle"
        self.calibration_message = "Complete Smart Zero Verification before auto zero."
        self.last_result = "No field zero executed in this session."
        self.last_failure_reason = ""
        self.last_guidance = ""

        self.factory_zero_offset = 0.0082
        self.previous_zero_offset = 0.0124
        self.applied_zero_offset = self.previous_zero_offset
        self.true_sensor_bias = 0.0185
        self.current_candidate_zero: float | None = None

        self.true_mass_flow = 18.0
        self.raw_mass_flow = 18.02
        self.display_mass_flow = 18.01
        self.live_zero = 0.012
        self.temperature_f = 75.5
        self.density_kg_m3 = 39.6
        self.drive_gain_pct = 34.0
        self.pressure_psi = 1040.0
        self.stability_index = 42.0

        self._record_history_locked()
        for _ in range(35):
            self._record_history_locked()
        self._push_log_locked(
            "simulator",
            "Session initialized. Meter is online with process flow still passing through the sensor.",
        )

    def _push_log_locked(self, category: str, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S", time.localtime())
        self.log.appendleft(
            {
                "time": timestamp,
                "category": category,
                "message": message,
            }
        )

    def _record_history_locked(self) -> None:
        self.history["mass_flow"].append(rounded(self.display_mass_flow))
        self.history["live_zero"].append(rounded(self.live_zero))
        self.history["drive_gain"].append(rounded(self.drive_gain_pct, 2))

    def advance(self, seconds: float | None = None) -> None:
        with self._lock:
            if seconds is None:
                now = time.monotonic()
                delta = now - self.last_update
                self.last_update = now
            else:
                delta = max(0.0, float(seconds))
                self.last_update = time.monotonic()
            self._advance_locked(delta)

    def fast_forward(self, seconds: float, step: float = 0.25) -> None:
        with self._lock:
            total = max(0.0, float(seconds))
            increment = max(0.05, float(step))
            loops = int(total // increment)
            remainder = total - (loops * increment)
            for _ in range(loops):
                self._advance_locked(increment)
            if remainder > 0:
                self._advance_locked(remainder)
            self.last_update = time.monotonic()

    def _advance_locked(self, delta: float) -> None:
        if delta <= 0:
            return

        steps = max(1, min(32, math.ceil(delta / 0.25)))
        step_delta = delta / steps

        for _ in range(steps):
            self.sim_time_sec += step_delta
            self._update_process_locked(step_delta)
            self._update_calibration_locked(step_delta)
            self.history_accumulator += step_delta
            while self.history_accumulator >= 0.5:
                self.history_accumulator -= 0.5
                self._record_history_locked()

    def _update_process_locked(self, delta: float) -> None:
        leak_factor = self.valve_leak_pct / 100.0
        vibration_factor = self.vibration_pct / 100.0
        emi_factor = self.emi_pct / 100.0
        drift_factor = self.temperature_drift_pct / 100.0

        if not self.downstream_valve_closed and not self.upstream_valve_closed:
            flow_target = 17.5 + (4.5 if self.regulator_bypass else 0.0)
            pressure_target = 1080.0 + (140.0 if self.regulator_bypass else 0.0)
        elif self.downstream_valve_closed and self.upstream_valve_closed:
            flow_target = 0.004 + (0.16 * leak_factor)
            pressure_target = 720.0 + (110.0 * leak_factor)
        else:
            flow_target = 0.18 + (0.75 * leak_factor)
            pressure_target = 885.0 + (85.0 * leak_factor)

        self.true_mass_flow += (flow_target - self.true_mass_flow) * min(1.0, delta * 1.4)
        self.pressure_psi += (pressure_target - self.pressure_psi) * min(1.0, delta * 0.75)

        base_temp = self.ambient_temp_f + (2.2 if not self.downstream_valve_closed else 0.7)
        if self.regulator_bypass:
            base_temp -= 3.0
        temperature_swing = 0.2 + (3.2 * drift_factor) + (0.9 * vibration_factor)
        temperature_target = base_temp + (temperature_swing * math.sin(self.sim_time_sec * 0.32))
        self.temperature_f += (temperature_target - self.temperature_f) * min(1.0, delta * 0.6)

        density_target = (
            37.5
            + (self.pressure_psi / 85.0)
            - ((self.temperature_f - 70.0) * 0.33)
            - (2.8 if not self.sensor_filled else 0.0)
            + (0.45 * math.sin(self.sim_time_sec * 0.2))
        )
        self.density_kg_m3 += (density_target - self.density_kg_m3) * min(1.0, delta * 0.8)

        bias_drift = (
            self.true_sensor_bias
            + (0.006 * vibration_factor)
            + (0.004 * emi_factor)
            + (0.005 * leak_factor)
            + (0.0012 * (self.temperature_f - self.ambient_temp_f))
            + (0.0015 * math.sin(self.sim_time_sec * 0.24))
        )
        if not self.sensor_filled:
            bias_drift += 0.010

        noise_sigma = (
            0.002
            + (0.010 * vibration_factor)
            + (0.006 * emi_factor)
            + (0.007 * drift_factor)
            + (0.012 * leak_factor)
        )
        noise = self._rng.gauss(0.0, noise_sigma)

        self.raw_mass_flow = self.true_mass_flow + bias_drift + noise
        self.display_mass_flow = self.raw_mass_flow - self.applied_zero_offset
        self.live_zero = (self.live_zero * 0.84) + (self.display_mass_flow * 0.16)

        drive_gain_target = (
            20.0
            + (self.vibration_pct * 0.75)
            + (self.emi_pct * 0.28)
            + (self.temperature_drift_pct * 0.42)
            + (11.0 if self.regulator_bypass else 0.0)
            + (9.0 if not self.sensor_filled else 0.0)
            + (abs(self.display_mass_flow) * 0.9)
        )
        self.drive_gain_pct += (drive_gain_target - self.drive_gain_pct) * min(1.0, delta * 1.1)

        stability_penalty = (
            min(48.0, abs(self.true_mass_flow) * 5.5)
            + (self.vibration_pct * 0.42)
            + (self.emi_pct * 0.24)
            + (self.temperature_drift_pct * 0.35)
            + (self.valve_leak_pct * 0.55)
            + (14.0 if self.regulator_bypass else 0.0)
            + (17.0 if not self.sensor_filled else 0.0)
            + (28.0 if self.high_severity_alert else 0.0)
        )
        if self.warmup_minutes < 20.0:
            stability_penalty += (20.0 - self.warmup_minutes) * 1.25
        self.stability_index = clamp(100.0 - stability_penalty, 0.0, 100.0)

    def _update_calibration_locked(self, delta: float) -> None:
        if not self.calibration_run:
            return

        run = self.calibration_run
        run.elapsed_sec += delta
        run.raw_samples.append(self.raw_mass_flow)
        run.display_samples.append(self.display_mass_flow)
        run.flow_samples.append(self.true_mass_flow)

        if run.elapsed_sec < run.duration_sec:
            return

        self._finalize_zero_locked()

    def _invalidate_verification_locked(self, reason: str) -> None:
        if not self.smart_zero_verified:
            return
        self.smart_zero_verified = False
        self._push_log_locked("verification", reason)

    def set_controls(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._advance_locked(time.monotonic() - self.last_update)
            self.last_update = time.monotonic()

            critical_change = False
            for name, value in updates.items():
                if name == "control_interface" and value in VALID_INTERFACES:
                    self.control_interface = value
                elif name == "warmup_minutes":
                    self.warmup_minutes = clamp(float(value), 0.0, 45.0)
                elif name == "sensor_filled":
                    self.sensor_filled = to_bool(value)
                    critical_change = True
                elif name == "downstream_valve_closed":
                    self.downstream_valve_closed = to_bool(value)
                    critical_change = True
                elif name == "upstream_valve_closed":
                    self.upstream_valve_closed = to_bool(value)
                    critical_change = True
                elif name == "regulator_bypass":
                    self.regulator_bypass = to_bool(value)
                    critical_change = True
                elif name == "high_severity_alert":
                    self.high_severity_alert = to_bool(value)
                    critical_change = True
                elif name == "low_severity_alert":
                    self.low_severity_alert = to_bool(value)
                elif name == "vibration_pct":
                    self.vibration_pct = clamp(float(value), 0.0, 100.0)
                    critical_change = True
                elif name == "emi_pct":
                    self.emi_pct = clamp(float(value), 0.0, 100.0)
                    critical_change = True
                elif name == "temperature_drift_pct":
                    self.temperature_drift_pct = clamp(float(value), 0.0, 100.0)
                    critical_change = True
                elif name == "valve_leak_pct":
                    self.valve_leak_pct = clamp(float(value), 0.0, 100.0)
                    critical_change = True
                elif name == "ambient_temp_f":
                    self.ambient_temp_f = clamp(float(value), 45.0, 120.0)
                    critical_change = True
                elif name == "zero_time_sec":
                    self.zero_time_sec = int(clamp(float(value), 5.0, 40.0))
                elif name == "advance_minutes":
                    self.warmup_minutes = clamp(self.warmup_minutes + float(value), 0.0, 45.0)

            if critical_change:
                self._invalidate_verification_locked(
                    "Smart Zero Verification was cleared because process conditions changed."
                )

            return self._serialize_locked()

    def trigger_action(self, action: str) -> dict[str, Any]:
        with self._lock:
            self._advance_locked(time.monotonic() - self.last_update)
            self.last_update = time.monotonic()

            if action == "run_smart_zero":
                self._run_smart_zero_locked()
            elif action == "start_zero":
                self._start_zero_locked()
            elif action == "restore_previous_zero":
                self._restore_previous_zero_locked()
            elif action == "restore_factory_zero":
                self._restore_factory_zero_locked()
            elif action == "reset":
                self._load_defaults_locked()
            elif action == "add_five_minutes":
                self.warmup_minutes = clamp(self.warmup_minutes + 5.0, 0.0, 45.0)
                self._push_log_locked("preparation", "Added 5 minutes of warm-up time to the transmitter.")

            return self._serialize_locked()

    def _build_checklist_locked(self) -> list[dict[str, Any]]:
        zero_flow_ok = abs(self.true_mass_flow) <= 0.03
        stable_ok = self.stability_index >= 72.0
        no_high_alert_ok = not self.high_severity_alert
        items = [
            {
                "label": "Warm-up complete",
                "ok": self.warmup_minutes >= 20.0,
                "detail": f"{rounded(self.warmup_minutes, 1)} min / 20 min minimum",
            },
            {
                "label": "Sensor filled",
                "ok": self.sensor_filled,
                "detail": "Required before verification and field zero",
            },
            {
                "label": "Downstream valve closed",
                "ok": self.downstream_valve_closed,
                "detail": "Procedure closes downstream valve first",
            },
            {
                "label": "Upstream valve closed",
                "ok": self.upstream_valve_closed,
                "detail": "Close upstream valve after downstream isolation",
            },
            {
                "label": "Zero-flow condition",
                "ok": zero_flow_ok,
                "detail": f"Simulated true flow {rounded(self.true_mass_flow)} kg/min",
            },
            {
                "label": "Stable process",
                "ok": stable_ok,
                "detail": f"Stability index {rounded(self.stability_index, 1)} / 100",
            },
            {
                "label": "Smart Zero Verification complete",
                "ok": self.smart_zero_verified,
                "detail": "Must be completed before auto zero",
            },
            {
                "label": "No high-severity alerts",
                "ok": no_high_alert_ok,
                "detail": "Low-severity alerts are permitted",
            },
        ]
        return items

    def _run_smart_zero_locked(self) -> None:
        checklist = self._build_checklist_locked()
        blocking = [item for item in checklist if item["label"] != "Smart Zero Verification complete" and not item["ok"]]
        if blocking:
            self.smart_zero_verified = False
            self.calibration_status = "blocked"
            summary = ", ".join(item["label"].lower() for item in blocking[:3])
            self.calibration_message = f"Smart Zero Verification failed. Resolve: {summary}."
            self.last_result = self.calibration_message
            self._push_log_locked("verification", self.calibration_message)
            return

        if abs(self.live_zero) <= 0.01:
            guidance = "Field Verification Zero is already near zero; field zero may not be required."
        else:
            guidance = "Verification passed. Auto zero is available if site practice still requires it."

        self.smart_zero_verified = True
        self.calibration_status = "verified"
        self.calibration_message = guidance
        self.last_result = f"Smart Zero Verification passed via {self.control_interface}."
        self.last_guidance = guidance
        self._push_log_locked("verification", self.last_result)

    def _start_zero_locked(self) -> None:
        if self.calibration_run:
            self.calibration_message = "Zero calibration is already running."
            return

        checklist = self._build_checklist_locked()
        blocking = [item for item in checklist if not item["ok"]]
        if blocking:
            summary = ", ".join(item["label"].lower() for item in blocking[:3])
            self.calibration_status = "blocked"
            self.calibration_message = f"Calibration blocked. Resolve: {summary}."
            self.last_failure_reason = self.calibration_message
            self._push_log_locked("calibration", self.calibration_message)
            return

        self.current_candidate_zero = None
        self.calibration_run = CalibrationRun(
            interface=self.control_interface,
            duration_sec=self.zero_time_sec,
        )
        self.calibration_status = "running"
        self.calibration_message = (
            f"Collecting zero data for {self.zero_time_sec} seconds using {self.control_interface}."
        )
        self._push_log_locked(
            "calibration",
            f"Auto zero started through {self.control_interface} with a {self.zero_time_sec}s collection window.",
        )

    def _finalize_zero_locked(self) -> None:
        run = self.calibration_run
        if not run:
            return

        self.calibration_run = None

        flow_average = statistics.fmean(abs(value) for value in run.flow_samples)
        raw_average = statistics.fmean(run.raw_samples)
        sample_spread = statistics.pstdev(run.raw_samples) if len(run.raw_samples) > 1 else 0.0
        required_stability = 68.0 + max(0, self.zero_time_sec - 20) * 0.7

        failure_reason = ""
        if self.high_severity_alert:
            failure_reason = "high-severity alert active"
        elif not self.sensor_filled:
            failure_reason = "sensor is not fully filled"
        elif not (self.downstream_valve_closed and self.upstream_valve_closed):
            failure_reason = "meter is not fully blocked in"
        elif flow_average > 0.03:
            failure_reason = "residual flow is still present"
        elif self.stability_index < required_stability:
            failure_reason = "environment is too unstable for the selected zero time"
        elif sample_spread > 0.018:
            failure_reason = "drive gain and noise prevented a repeatable zero sample"

        self.current_candidate_zero = rounded(raw_average)

        if failure_reason:
            self.calibration_status = "failed"
            self.last_failure_reason = failure_reason
            self.calibration_message = (
                "Calibration Failed. "
                f"Reason: {failure_reason}. Reduce vibration/EMI, confirm valve seal, or lower Zero Time and retry."
            )
            self.last_result = self.calibration_message
            self._push_log_locked("calibration", self.calibration_message)
            return

        self.previous_zero_offset = self.applied_zero_offset
        self.applied_zero_offset = raw_average
        self.calibration_status = "success"
        self.calibration_message = (
            "Calibration Successful. "
            f"Applied zero updated to {rounded(self.applied_zero_offset)} kg/min."
        )
        self.last_result = self.calibration_message
        self._push_log_locked("calibration", self.calibration_message)

    def _restore_previous_zero_locked(self) -> None:
        if self.control_interface == "Field Communicator":
            self.calibration_status = "unsupported"
            self.calibration_message = (
                "Restore Previous Zero is not supported from Field Communicator in the supplied procedure."
            )
            self._push_log_locked("restore", self.calibration_message)
            return

        self.applied_zero_offset = self.previous_zero_offset
        self.calibration_status = "restored"
        self.calibration_message = (
            f"Previous zero restored to {rounded(self.applied_zero_offset)} kg/min via {self.control_interface}."
        )
        self.last_result = self.calibration_message
        self._push_log_locked("restore", self.calibration_message)

    def _restore_factory_zero_locked(self) -> None:
        self.applied_zero_offset = self.factory_zero_offset
        self.calibration_status = "restored"
        self.calibration_message = (
            f"Factory zero restored to {rounded(self.applied_zero_offset)} kg/min via {self.control_interface}."
        )
        self.last_result = self.calibration_message
        self._push_log_locked("restore", self.calibration_message)

    def _procedure_stage_locked(self) -> str:
        if self.calibration_run:
            return "Zero Collection"
        if self.warmup_minutes < 20.0:
            return "Preparation"
        if not self.downstream_valve_closed:
            return "Preparation - close downstream valve"
        if not self.upstream_valve_closed:
            return "Preparation - close upstream valve"
        if not self.smart_zero_verified:
            return "Smart Zero Verification"
        if self.calibration_status == "success":
            return "Post-Procedure Validation"
        return "Ready for Auto Zero"

    def _guidance_locked(self) -> str:
        if self.high_severity_alert:
            return "High-severity alerts block zeroing per the procedure."
        if self.warmup_minutes < 20.0:
            remaining = rounded(20.0 - self.warmup_minutes, 1)
            return f"Warm-up incomplete. Add {remaining} more minutes before verification."
        if not self.downstream_valve_closed:
            return "Close the downstream isolation valve first."
        if not self.upstream_valve_closed:
            return "Close the upstream isolation valve to fully block in the meter."
        if abs(self.true_mass_flow) > 0.03:
            return "Residual flow is still present. Confirm valve seal and stabilization."
        if self.stability_index < 72.0:
            return "Process conditions are too noisy. Reduce vibration, EMI, or temperature drift."
        if not self.smart_zero_verified:
            return "Run Smart Zero Verification before zero calibration."
        if abs(self.live_zero) <= 0.01:
            return "Live zero is already near zero; field zero may not be required."
        return "Ready to calibrate. Use the selected interface path and monitor post-zero readings."

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._advance_locked(time.monotonic() - self.last_update)
            self.last_update = time.monotonic()
            return self._serialize_locked()

    def _serialize_locked(self) -> dict[str, Any]:
        checklist = self._build_checklist_locked()
        guidance = self._guidance_locked()
        running = self.calibration_run is not None
        progress = 0.0
        if self.calibration_run:
            progress = clamp(self.calibration_run.elapsed_sec / self.calibration_run.duration_sec, 0.0, 1.0)

        interface = self.control_interface
        return {
            "title": "Rosemount Micro Motion Zero Calibration Simulator",
            "training_note": (
                "Training simulator based on the supplied SOP. It does not command real field hardware."
            ),
            "control_interface": interface,
            "paths": {
                "zero_calibration": ZERO_PATHS[interface],
                "restore_previous_zero": RESTORE_PREVIOUS_PATHS.get(interface, "Not supported"),
                "restore_factory_zero": RESTORE_FACTORY_PATHS[interface],
            },
            "controls": {
                "warmup_minutes": rounded(self.warmup_minutes, 1),
                "sensor_filled": self.sensor_filled,
                "downstream_valve_closed": self.downstream_valve_closed,
                "upstream_valve_closed": self.upstream_valve_closed,
                "regulator_bypass": self.regulator_bypass,
                "high_severity_alert": self.high_severity_alert,
                "low_severity_alert": self.low_severity_alert,
                "vibration_pct": rounded(self.vibration_pct, 1),
                "emi_pct": rounded(self.emi_pct, 1),
                "temperature_drift_pct": rounded(self.temperature_drift_pct, 1),
                "valve_leak_pct": rounded(self.valve_leak_pct, 1),
                "ambient_temp_f": rounded(self.ambient_temp_f, 1),
                "zero_time_sec": self.zero_time_sec,
            },
            "measurements": {
                "mass_flow_rate": rounded(self.display_mass_flow),
                "true_mass_flow": rounded(self.true_mass_flow),
                "live_zero": rounded(self.live_zero),
                "temperature_f": rounded(self.temperature_f, 1),
                "density_kg_m3": rounded(self.density_kg_m3, 2),
                "drive_gain_pct": rounded(self.drive_gain_pct, 1),
                "pressure_psi": rounded(self.pressure_psi, 0),
                "stability_index": rounded(self.stability_index, 1),
            },
            "zero_offsets": {
                "applied": rounded(self.applied_zero_offset),
                "previous": rounded(self.previous_zero_offset),
                "factory": rounded(self.factory_zero_offset),
                "candidate": self.current_candidate_zero,
            },
            "calibration": {
                "running": running,
                "progress": rounded(progress, 3),
                "status": self.calibration_status,
                "message": self.calibration_message,
                "last_result": self.last_result,
                "last_failure_reason": self.last_failure_reason,
            },
            "procedure_stage": self._procedure_stage_locked(),
            "guidance": guidance,
            "smart_zero_verified": self.smart_zero_verified,
            "checklist": checklist,
            "history": {
                key: list(values)
                for key, values in self.history.items()
            },
            "log": list(self.log),
            "sim_time_sec": rounded(self.sim_time_sec, 1),
        }
