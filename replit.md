# Rosemount Zero Calibration Simulator

## Overview
A Python/Flask training simulator for the Emerson Rosemount Micro Motion zero-calibration workflow. Models the full SOP flow including warm-up/blocked-in preconditions, Smart Zero Verification, zero-time adjustment, calibration success/failure behavior, and zero restore paths.

## Project Structure
- `app.py` - Flask web application with REST API endpoints
- `simulator.py` - Core simulation logic (ZeroCalibrationSimulator)
- `templates/index.html` - Single-page frontend UI
- `static/app.js` - Frontend JavaScript
- `static/styles.css` - Styling
- `tests/test_simulator.py` - Unit tests

## Running the App
The app runs on port 5000 via the "Start application" workflow:
```
python app.py
```

## API Endpoints
- `GET /` - Main UI
- `GET /api/state` - Current simulator state (snapshot)
- `POST /api/control` - Update simulator controls
- `POST /api/action` - Trigger simulator actions
- `GET /device-image` - SVG flow meter image
- `GET /brand-logo` - VoltaGrid logo

## Dependencies
- Flask >= 3.0
- gunicorn >= 21.0 (for production deployment)

## Deployment
Configured for autoscale deployment using gunicorn:
```
gunicorn --bind=0.0.0.0:5000 --reuse-port app:app
```
