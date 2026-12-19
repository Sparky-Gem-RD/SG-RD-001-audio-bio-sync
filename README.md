# SG-RD-001: Audio-Bio Sync (The Active Calibration Protocol)
### Longitudinal Physiological Monitoring & Anomaly Detection via Standardized Auditory Stimuli

[![License: CC0-1.0](https://img.shields.io/badge/Spec%20License-CC0%201.0-lightgrey.svg)](LICENSE-CC0)
[![License: MIT](https://img.shields.io/badge/Code%20License-MIT-blue.svg)](LICENSE-MIT)
[![Release](https://img.shields.io/badge/Release-v1.0.0-brightgreen.svg)]()
<!-- Replace with minted Zenodo DOI badge after creating GitHub release -->
<!-- [![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.XXXXXXX.svg)](https://doi.org/10.5281/zenodo.XXXXXXX) -->

An open-source, device-agnostic physiological signal-processing protocol that replaces noisy passive wearable tracking with a repeatable **Active Calibration Event**.

By presenting the exact same timestamp-locked auditory anchor stimulus (constant duration, tempo, and build-up/drop/recovery geometry) at recurring intervals over months and years, **SG-RD-001** holds the external stimulus constant and isolates changes in the user's **autonomic reactivity and cardiovascular recovery efficiency** against a personal SHA-256-verified **Golden Baseline**.

> **Disclaimer:** Research and personal wellness digital biomarker protocol—non-diagnostic and not intended to replace clinical medical evaluation.

---

## Architecture at a Glance

```mermaid
flowchart LR
    A[Standardized Audio Anchor<br/>Rest | Build | Drop | Recovery] --> B[Biometric Capture<br/>PPG / ECG / GSR / Resp]
    B --> C[Phase Feature Extractor<br/>RMSSD + Norm HR + k_rec + Coherence]
    C -- Year 0 --> D[(Golden Baseline<br/>SHA-256 Sealed)]
    C -- Interval Re-Test --> E[Habituation & Confounder Gate]
    D --> F[Longitudinal Delta Analyzer]
    E --> F
    F --> G[Engine Light Biomarker<br/>GREEN / YELLOW / RED]
```

---

## Repository Contents

| File | Description |
| :--- | :--- |
| `SPECIFICATION.md` | Full enabling technical spec, signal-processing math (RMSSD, exponential recovery $k_{	ext{rec}}$, habituation curve $H(n)$), and 6 patent-proofing variants. |
| `TDCOMMONS_DISCLOSURE.md` | Clean, copy-paste-ready defensive publication formatted for Technical Disclosure Commons (TDCommons). |
| `schemas/calibration_profile.schema.json` | JSON Schema (Draft 2020-12) for portable, device-agnostic Golden Baseline calibration profiles. |
| `src/audio_bio_sync.py` | Zero-dependency Python 3 reference engine implementing feature extraction, Golden Baseline aggregation, habituation compensation, confounder quarantining, and multi-year simulation. |
| `tests/test_audio_bio_sync.py` | Automated 7-test verification suite covering RMSSD accuracy, exponential recovery fitting, tamper detection, habituation compensation, confounder gating, and persistence alerts. |
| `CITATION.cff` & `.zenodo.json` | Automated citation & Zenodo DOI metadata files. |
| `LICENSE-CC0` & `LICENSE-MIT` | Dual licensing: **CC0 1.0** (Public Domain) for specs/prior art; **MIT** for code. |

---

## Quickstart (Zero External Dependencies)

Requires Python 3.9+.

```bash
# Run the built-in Year 0 -> Year 5 longitudinal simulation
python3 src/audio_bio_sync.py

# Run the full 7-test verification suite
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

---

## Licensing & Open Prior-Art Intent

* **Technical Specification, Schemas & Defensive Disclosure:** Dedicated to the public domain under **CC0 1.0 Universal** (`LICENSE-CC0`) so anyone—individuals, researchers, wearable developers, or open-science communities—can implement, remix, and build freely without patent lock-in.
* **Reference Python Implementation:** Released under the **MIT License** (`LICENSE-MIT`).

Built by **Sparky & Gem** (`Infinite Game`).
