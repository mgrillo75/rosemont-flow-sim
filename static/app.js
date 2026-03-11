const state = {
  latest: null,
  polling: null,
};

const controls = {
  interface: document.querySelector("#control-interface"),
  warmup: document.querySelector("#warmup-slider"),
  zeroTime: document.querySelector("#zero-time-slider"),
  ambient: document.querySelector("#ambient-slider"),
  vibration: document.querySelector("#vibration-slider"),
  emi: document.querySelector("#emi-slider"),
  drift: document.querySelector("#drift-slider"),
  leak: document.querySelector("#leak-slider"),
  sensorFilled: document.querySelector("#sensor-filled-toggle"),
  bypass: document.querySelector("#bypass-toggle"),
  highAlert: document.querySelector("#high-alert-toggle"),
  lowAlert: document.querySelector("#low-alert-toggle"),
};

const charts = {
  flow: document.querySelector("#flow-chart"),
  zero: document.querySelector("#zero-chart"),
  drive: document.querySelector("#drive-chart"),
};

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }

  return response.json();
}

function safeNumber(value, digits = 1) {
  return Number(value).toFixed(digits);
}

function signedNumber(value, digits = 4) {
  const amount = Number(value);
  return `${amount >= 0 ? "+" : ""}${amount.toFixed(digits)}`;
}

function setText(selector, value) {
  const node = document.querySelector(selector);
  if (node) {
    node.textContent = value;
  }
}

function syncInput(input, value) {
  if (!input) {
    return;
  }
  if (input.type === "checkbox") {
    input.checked = Boolean(value);
    return;
  }
  if (document.activeElement !== input) {
    input.value = value;
  }
}

function renderChecklist(items) {
  const list = document.querySelector("#checklist-items");
  list.innerHTML = "";

  items.forEach((item) => {
    const row = document.createElement("li");
    row.className = item.ok ? "ok" : "fail";
    row.innerHTML = `<strong>${item.label}</strong><span>${item.detail}</span>`;
    list.appendChild(row);
  });
}

function renderLog(entries) {
  const list = document.querySelector("#event-log");
  list.innerHTML = "";

  entries.forEach((entry) => {
    const row = document.createElement("li");
    row.innerHTML = `<strong>${entry.time} - ${entry.category}</strong><span>${entry.message}</span>`;
    list.appendChild(row);
  });
}

function renderChart(canvas, values, strokeColor, fillColor) {
  if (!canvas) {
    return;
  }

  const context = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  context.clearRect(0, 0, width, height);

  context.fillStyle = "rgba(255, 255, 255, 0.04)";
  context.fillRect(0, 0, width, height);

  if (!values.length) {
    return;
  }

  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(0.001, max - min);

  context.beginPath();
  values.forEach((value, index) => {
    const x = (index / Math.max(1, values.length - 1)) * width;
    const y = height - (((value - min) / span) * (height - 16) + 8);
    if (index === 0) {
      context.moveTo(x, y);
    } else {
      context.lineTo(x, y);
    }
  });

  context.lineWidth = 2.5;
  context.strokeStyle = strokeColor;
  context.stroke();

  context.lineTo(width, height);
  context.lineTo(0, height);
  context.closePath();
  context.fillStyle = fillColor;
  context.fill();
}

function updateScene(data) {
  const massFlow = Math.abs(data.measurements.mass_flow_rate);
  const flowOpacity = Math.min(1, massFlow / 18);
  document.documentElement.style.setProperty("--flow-opacity", `${0.12 + flowOpacity * 0.88}`);
  document.documentElement.style.setProperty(
    "--stability-angle",
    `${Math.max(12, data.measurements.stability_index * 1.8)}deg`,
  );

  document.querySelector("#scene-downstream").classList.toggle(
    "closed",
    data.controls.downstream_valve_closed,
  );
  document.querySelector("#scene-upstream").classList.toggle(
    "closed",
    data.controls.upstream_valve_closed,
  );

  const verifiedLed = document.querySelector("#verified-led");
  const alertLed = document.querySelector("#alert-led");
  if (verifiedLed) {
    verifiedLed.classList.toggle("active", data.smart_zero_verified);
  }
  if (alertLed) {
    alertLed.classList.toggle("active", data.controls.high_severity_alert);
  }
}

function render(data) {
  state.latest = data;

  setText("#sim-title", data.title);
  setText("#training-note", data.training_note);
  setText("#stage-pill", data.procedure_stage);
  setText("#interface-pill", data.control_interface);
  setText("#guidance-text", data.guidance);
  setText("#screen-rate", Number(data.measurements.mass_flow_rate).toFixed(4));
  setText("#screen-stage", data.procedure_stage);
  setText("#live-zero-value", signedNumber(data.measurements.live_zero));
  setText("#drive-gain-value", `${safeNumber(data.measurements.drive_gain_pct, 1)}%`);
  setText("#density-value", `${safeNumber(data.measurements.density_kg_m3, 2)} kg/m3`);
  setText("#temperature-value", `${safeNumber(data.measurements.temperature_f, 1)} F`);
  setText("#pressure-value", `${safeNumber(data.measurements.pressure_psi, 0)} psi`);
  setText("#zero-path", data.paths.zero_calibration);
  setText("#restore-previous-path", data.paths.restore_previous_zero);
  setText("#restore-factory-path", data.paths.restore_factory_zero);
  setText("#warmup-value", `${safeNumber(data.controls.warmup_minutes, 1)} min`);
  setText("#zero-time-value", `${data.controls.zero_time_sec} s`);
  setText("#ambient-value", `${safeNumber(data.controls.ambient_temp_f, 1)} F`);
  setText("#vibration-value", `${safeNumber(data.controls.vibration_pct, 0)}%`);
  setText("#emi-value", `${safeNumber(data.controls.emi_pct, 0)}%`);
  setText("#drift-value", `${safeNumber(data.controls.temperature_drift_pct, 0)}%`);
  setText("#leak-value", `${safeNumber(data.controls.valve_leak_pct, 0)}%`);
  setText("#stability-value", safeNumber(data.measurements.stability_index, 0));
  setText("#calibration-status", data.calibration.status);
  setText("#verification-status", data.smart_zero_verified ? "complete" : "pending");
  setText("#calibration-message", data.calibration.message);
  setText("#downstream-state", data.controls.downstream_valve_closed ? "Closed" : "Open");
  setText("#upstream-state", data.controls.upstream_valve_closed ? "Closed" : "Open");

  document.querySelector("#progress-bar").style.width = `${data.calibration.progress * 100}%`;
  document.querySelector("#toggle-downstream").classList.toggle(
    "closed",
    data.controls.downstream_valve_closed,
  );
  document.querySelector("#toggle-upstream").classList.toggle(
    "closed",
    data.controls.upstream_valve_closed,
  );
  document.querySelector("#restore-previous").disabled =
    data.control_interface === "Field Communicator";

  syncInput(controls.interface, data.control_interface);
  syncInput(controls.warmup, data.controls.warmup_minutes);
  syncInput(controls.zeroTime, data.controls.zero_time_sec);
  syncInput(controls.ambient, data.controls.ambient_temp_f);
  syncInput(controls.vibration, data.controls.vibration_pct);
  syncInput(controls.emi, data.controls.emi_pct);
  syncInput(controls.drift, data.controls.temperature_drift_pct);
  syncInput(controls.leak, data.controls.valve_leak_pct);
  syncInput(controls.sensorFilled, data.controls.sensor_filled);
  syncInput(controls.bypass, data.controls.regulator_bypass);
  syncInput(controls.highAlert, data.controls.high_severity_alert);
  syncInput(controls.lowAlert, data.controls.low_severity_alert);

  renderChecklist(data.checklist);
  renderLog(data.log);
  renderChart(charts.flow, data.history.mass_flow, "#78dfc9", "rgba(120, 223, 201, 0.14)");
  renderChart(charts.zero, data.history.live_zero, "#f2b469", "rgba(242, 180, 105, 0.14)");
  renderChart(charts.drive, data.history.drive_gain, "#9abddd", "rgba(154, 189, 221, 0.14)");
  updateScene(data);
}

async function loadState() {
  const response = await fetch("/api/state");
  if (!response.ok) {
    throw new Error(`State fetch failed: ${response.status}`);
  }
  const data = await response.json();
  render(data);
}

function bindControl(input, key, parser = (value) => value) {
  input.addEventListener("change", async () => {
    const value = input.type === "checkbox" ? input.checked : parser(input.value);
    const data = await postJson("/api/control", { updates: { [key]: value } });
    render(data);
  });
}

function bindAction(buttonId, action) {
  document.querySelector(buttonId).addEventListener("click", async () => {
    const data = await postJson("/api/action", { action });
    render(data);
  });
}

function bindValve(buttonId, key) {
  document.querySelector(buttonId).addEventListener("click", async () => {
    if (!state.latest) {
      return;
    }
    const current = state.latest.controls[key];
    const data = await postJson("/api/control", { updates: { [key]: !current } });
    render(data);
  });
}

function bindEvents() {
  bindControl(controls.interface, "control_interface");
  bindControl(controls.warmup, "warmup_minutes", Number);
  bindControl(controls.zeroTime, "zero_time_sec", Number);
  bindControl(controls.ambient, "ambient_temp_f", Number);
  bindControl(controls.vibration, "vibration_pct", Number);
  bindControl(controls.emi, "emi_pct", Number);
  bindControl(controls.drift, "temperature_drift_pct", Number);
  bindControl(controls.leak, "valve_leak_pct", Number);
  bindControl(controls.sensorFilled, "sensor_filled");
  bindControl(controls.bypass, "regulator_bypass");
  bindControl(controls.highAlert, "high_severity_alert");
  bindControl(controls.lowAlert, "low_severity_alert");

  bindValve("#toggle-downstream", "downstream_valve_closed");
  bindValve("#toggle-upstream", "upstream_valve_closed");

  bindAction("#add-five-minutes", "add_five_minutes");
  bindAction("#run-smart-zero", "run_smart_zero");
  bindAction("#start-zero", "start_zero");
  bindAction("#restore-previous", "restore_previous_zero");
  bindAction("#restore-factory", "restore_factory_zero");
  bindAction("#reset-sim", "reset");
}

async function bootstrap() {
  bindEvents();
  await loadState();
  state.polling = window.setInterval(async () => {
    try {
      await loadState();
    } catch (error) {
      console.error(error);
    }
  }, 850);
}

bootstrap().catch((error) => {
  console.error(error);
});
