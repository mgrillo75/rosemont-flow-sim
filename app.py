from __future__ import annotations

from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, send_file

from simulator import ZeroCalibrationSimulator


BASE_DIR = Path(__file__).resolve().parent
DEVICE_IMAGE = BASE_DIR / "flow-meter_1.svg"
BRAND_LOGO = BASE_DIR / "VoltaGrid_Logo_S_Rev.png"

app = Flask(__name__)
simulator = ZeroCalibrationSimulator()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/state")
def api_state():
    return jsonify(simulator.snapshot())


@app.post("/api/control")
def api_control():
    payload = request.get_json(silent=True) or {}
    updates = payload.get("updates") or {}
    return jsonify(simulator.set_controls(updates))


@app.post("/api/action")
def api_action():
    payload = request.get_json(silent=True) or {}
    action = payload.get("action", "")
    return jsonify(simulator.trigger_action(action))


@app.get("/device-image")
def device_image():
    return send_file(DEVICE_IMAGE, mimetype="image/svg+xml")


@app.get("/brand-logo")
def brand_logo():
    return send_file(BRAND_LOGO, mimetype="image/png")


@app.get("/favicon.ico")
def favicon():
    return Response(status=204)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
