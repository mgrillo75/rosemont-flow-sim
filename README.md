# Rosemount Zero Calibration Simulator

Python training simulator for the Emerson Rosemount Micro Motion zero-calibration workflow. The simulator is based on:

- `GAS-PRO-040 - Emerson Rosemount Micro Motion Coriolis Meter Zero Calibration Rev. 0.pdf`
- `prod-flow-micro-motion-5700-pdp-1-straightview.jpg`

It models the SOP flow:

- warm-up and blocked-in preconditions
- Smart Zero Verification
- zero-time adjustment
- zero calibration success and failure behavior
- previous/factory zero restore paths
- Field Communicator restore limitation from the provided procedure

## Run

```powershell
remove e
```

Open `http://127.0.0.1:5000`.

## Test

```powershell
python -m unittest discover -s tests -v
```

## Note

This is a training simulator only. It does not command or validate real field hardware.
