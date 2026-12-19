# SG-RD-001 Technical Specification
## System and Method for Longitudinal Physiological Monitoring and Anomaly Detection via Standardized Auditory Stimuli ("The Active Calibration Protocol" / "Audio-Bio Sync")

**Release:** `v1.0.0` (Open-Source Prior Art & Reference Architecture)  
**Author:** Sparky & Gem  
**Date:** December 19, 2026 (Original Conception: February 5, 2026)  
**License:** Specification & Prior-Art Disclosure dedicated to the Public Domain under **CC0 1.0 Universal**; Reference Code under **MIT License**.

> **Non-Diagnostic Notice:** SG-RD-001 is an open-source physiological signal-processing protocol and early-warning digital biomarker architecture for research and personal wellness monitoring. Outputs (`GREEN` / `YELLOW` / `RED`) are informational trend indicators and are not a substitute for clinical diagnosis.

---

## 1. Problem Statement & Motivation

Contemporary consumer wearables and ambulatory health monitors suffer from two fundamental measurement failures:

1. **Confounded Passive Telemetry ("Noisy Data"):** Continuous passive monitoring across walking, commuting, work stress, posture shifts, and caffeine intake mixes hundreds of uncontrolled environmental variables together, making it difficult to detect subtle multi-year declines in autonomic resilience.
2. **Reactive Acute Alerting:** Existing threshold alerts trigger only *after* acute physiological events occur (e.g., severe arrhythmia or tachycardia), rather than isolating gradual systemic drift in cardiovascular recovery or autonomic responsiveness months or years before clinical presentation.

**SG-RD-001 ("Audio-Bio Sync" / "The Active Calibration Protocol")** replaces passive background guessing with a controlled, repeatable **Active Calibration Event**: presenting a fixed, timestamp-locked auditory anchor stimulus (such as a musical composition with a constant tempo and well-defined crescendo-and-release dynamic structure, or a standardized psychoacoustic ramp) at recurring intervals so the **stimulus remains constant** and the **user's biological response becomes the isolated primary variable**.

---

## 2. System Architecture: Active Calibration & Delta Engine

```mermaid
flowchart TD
    A[Standardized Anchor Stimulus<br/>Fixed Duration, Tempo & Phase Windows] --> B[Timestamp-Locked Playback<br/>P0: Rest | P1: Build-up | P2: Drop/Peak | P3: Recovery]
    C[Biometric Sensor Stream<br/>Wrist PPG, ECG Strap, In-Ear Optical, GSR, Resp] --> D[Phase Feature Extractor<br/>Offset-Normalized HR, RMSSD HRV, GSR Delta, k_rec, Coherence]
    B --> D
    D --> E{Calibration Mode?}
    E -- Year 0 Baseline --> F[(Golden Baseline Signature<br/>Mean/Std Waveforms + SHA-256)]
    E -- Interval Check --> G[Habituation & Confounder Module<br/>H_n Familiarity Curve + Acute Tag Filter]
    F --> H[Longitudinal Delta Analyzer<br/>Waveform Z-Score + Signed % Deltas]
    G --> H
    H --> I[Persistence State Machine<br/>GREEN / YELLOW / RED Biomarker Output]
```

### Four Structural Stimulus Phases
Every Anchor Stimulus of total duration $T$ is partitioned into four deterministic time windows:
* **$P_0$ — Pre-Stimulus Rest (`rest`):** Captures the session's immediate resting heart rate $\overline{HR}_0$ and tonic electrodermal baseline $\overline{GSR}_0$ so benign day-to-day baseline shifts are removed via offset normalization.
* **$P_1$ — Sympathetic Build-up (`buildup`):** Rising tempo, spectral density, or loudness ramp that induces a predictable, graded autonomic load.
* **$P_2$ — Peak / Drop Transient (`drop_peak`):** Peak emotional/acoustic transition eliciting measurable peak heart-rate elevation, short-term HRV modulation, and phasic galvanic skin conductance surge ($\Delta GSR_{\text{drop}}$).
* **$P_3$ — Post-Drop Stabilization & Recovery (`recovery`):** Dynamic release phase measuring parasympathetic rebound and exponential heart-rate recovery efficiency ($k_{\text{rec}}$).

---

## 3. Mathematical Signal-Processing Formulation

### 3.1 Offset Normalization & Phase HRV (RMSSD)
To remove benign daily resting-rate variance while preserving stimulus-evoked reactivity, the raw heart-rate waveform $HR(t)$ is normalized against its session rest phase $P_0$:

$$\Delta HR(t) = HR(t) - \overline{HR}_{P_0}$$

Short-term parasympathetic heart-rate variability during $P_1$ and $P_2$ is computed from inter-beat intervals $\{RR_1, \dots, RR_N\}$ (in ms) via Root Mean Square of Successive Differences:

$$\text{RMSSD} = \sqrt{\frac{1}{N-1}\sum_{i=1}^{N-1}\left(RR_{i+1} - RR_i\right)^2}$$

### 3.2 Exponential Post-Drop Recovery Constant ($k_{\text{rec}}$)
During the stabilization window $P_3$, heart-rate recovery back toward resting baseline $HR_\infty$ is modeled as first-order exponential decay:

$$HR(t) - HR_\infty = \left(HR_{\text{peak}} - HR_\infty\right) e^{-k_{\text{rec}}(t - t_{\text{drop}})}$$

Ordinary least-squares regression on $\ln\!\big(\frac{HR(t) - HR_\infty}{HR_{\text{peak}} - HR_\infty}\big) = -k_{\text{rec}}\,\Delta t$ yields a single scale-invariant cardiovascular resilience constant $k_{\text{rec}}$ ($\text{s}^{-1}$). A declining $k_{\text{rec}}$ across years directly quantifies slowed vagal recovery independent of resting HR shifts.

### 3.3 Breath–Beat Coherence Score
When a respiratory sensor (chest belt, PPG-derived respiration, or microphone breath envelope) is available, cardiorespiratory coherence is computed as normalized cross-correlation $|\rho(HR, Resp)| \in [0, 1]$ (with lag-1 cardiac autocorrelation smoothness as a deterministic fallback when no respiratory trace is present).

### 3.4 Habituation Compensation Model
Repeated exposure to the exact same musical track over months or years can cause benign neural habituation (predictable damping of sympathetic arousal). To separate **familiarity** from **physiological decay**, SG-RD-001 applies an exponential habituation curve to stimulus-evoked arousal channels ($\Delta HR(t)$ and $\Delta GSR_{\text{drop}}$) at exposure index $n$:

$$H(n) = h_\infty + (1 - h_\infty)\,e^{-\beta n}$$

with default $h_\infty = 0.85$ and $\beta = 0.08$. Crucially, $H(n)$ is **not** applied to $k_{\text{rec}}$ (fundamental cardiovascular recovery kinetics remain an objective physiological invariant). Alternatively, rotating across an **Isomorphic Anchor Pool** (tracks matched in BPM ramp, dynamic range, and phase geometry) resets $H(n) \to 1.0$.

### 3.5 Longitudinal Delta Analysis & "Engine Light" State Machine
Given a SHA-256-verified **Golden Baseline** (mean waveform $\mu(t)$, variance envelope $\sigma(t)$, baseline $\text{RMSSD}_0$, $\Delta GSR_0$, $k_{\text{rec},0}$, and $\text{Coh}_0$), each new session produces:

1. **Habituation-Adjusted Waveform Deviation:**
   $$\overline{Z} = \frac{1}{T}\sum_{t=1}^{T} \frac{\left|\Delta HR(t) - H(n)\,\mu(t)\right|}{\max(\sigma(t), \sigma_{\min})}$$
2. **Signed Percentage Deltas:**
   $$\delta_{k} = \frac{k_{\text{rec}} - k_{\text{rec},0}}{k_{\text{rec},0}} \times 100\%, \quad
     \delta_{\text{HRV}} = \frac{\text{RMSSD}_{\text{drop}} - \text{RMSSD}_0}{\text{RMSSD}_0} \times 100\%, \quad
     \delta_{\text{GSR}} = \frac{\Delta GSR - H(n)\Delta GSR_0}{H(n)\Delta GSR_0} \times 100\%$$
3. **Composite Decay Score:**
   $$D_{\text{comp}} = 0.40\max(0, -\delta_k) + 0.30\max(0, -\delta_{\text{HRV}}) + 0.15\max(0, -\delta_{\text{GSR}}) + 0.15\max(0, -\delta_{\text{Coh}})$$
4. **Confounder-Gated Persistence Alerting:**
   * **CONFOUNDED_RETEST:** Deviations recorded alongside acute logged confounders (high caffeine $\ge 250\text{ mg}$, sleep debt $\ge 3\text{ h}$, or acute illness) are quarantined rather than firing false longitudinal alarms.
   * **GREEN:** $D_{\text{comp}} \le 5\%$ (or mild sub-threshold drift $< 15\%$).
   * **YELLOW:** Sustained recovery decay $\ge 15\%$ or drop-phase HRV dampening $\ge 20\%$ confirmed across $M \ge 2$ consecutive clean checks.
   * **RED:** Severe delayed recovery ($\ge 30\%$), composite decay $\ge 30\%$, or $\overline{Z} \ge 3.0$ confirmed across consecutive clean checks.

---

## 4. Patent-Proofing Variants & Alternative Embodiments

To establish broad enabling prior art and prevent narrow circumvention, this specification explicitly discloses and dedicates to the public domain the following embodiments:

* **Variant A — Non-Musical Psychoacoustic Ramps & Isomorphic Anchor Pools:** Replacing user-selected songs with standardized non-musical acoustic stimuli (calibrated swept-frequency sine crescendos, pink-noise amplitude envelopes, rhythmic click accelerations, or binaural beat ramps) or rotating across a library of structurally isomorphic compositions to eliminate habituation and copyright dependencies.
* **Variant B — Cross-Modal Standardized Calibration Stimuli:** Extending the identical Active Calibration Event to non-auditory constant stimuli—including wrist/chest haptic vibration ramps, controlled visual luminance/optic-flow sequences on head-mounted displays, or mild thermal micro-pulses—for hearing-impaired users or clinical autonomic labs.
* **Variant C — Heterogeneous & Contactless Biometric Sensing:** Capturing the timestamp-locked physiological response from any combination of wrist-worn optical PPG watches, ECG chest straps, smart rings, in-ear optical PPG/EEG earbuds, cuffless blood-pressure / pulse-transit-time sensors, neural interfaces, or contactless remote PPG (camera rPPG) and mmWave radar sensors.
* **Variant D — Covariate-Adjusted Longitudinal Regression:** Extending simple $P_0$ rest-offset subtraction with multivariate covariate adjustment controlling for circadian time-of-day, ambient temperature, recent aerobic training load, medication schedules, and sleep quality scores.
* **Variant E — Privacy-Preserving On-Device Signatures:** Storing the `calibration_profile.schema.json` Golden Baseline strictly on-device with SHA-256 tamper protection and client-side encryption, exporting only anonymized longitudinal delta vectors ($D_{\text{comp}}, \delta_k, \delta_{\text{HRV}}$) when a user elects to share trends with a clinician.
* **Variant F — Closed-Loop Biofeedback & Cohort Efficacy Tracking:** Coupling confirmed `YELLOW`/`RED` shifts into automated guided respiratory pacing (slowing acoustic tempo to entrain vagal rebound) or using standardized Active Calibration Events as objective digital endpoints in longitudinal fitness, pharmacological, or stress-recovery studies.
