"""
SG-RD-001: System and Method for Longitudinal Physiological Monitoring and
Anomaly Detection via Standardized Auditory Stimuli
("The Active Calibration Protocol" / "Audio-Bio Sync")

Reference Implementation v1.0.0
Author: Sparky & Gem
License: MIT License (Code) | CC0 1.0 Universal (Protocol Specification)

Zero-dependency Python 3 reference implementation demonstrating:
1. Standardized Phase-Segmented Auditory Anchor Definition (Rest, Build-up, Drop/Peak, Recovery)
2. Biometric Feature Extraction (RMSSD HRV, Baseline-Normalized HR Delta, GSR Surge,
   Exponential Post-Drop Recovery Constant k_rec, Breath-Beat Coherence)
3. Golden Baseline ("Calibration Signature") Aggregation with SHA-256 Integrity Checksum
4. Habituation Compensation Model separating neural familiarity from biological decay
5. Longitudinal Delta Analysis & GREEN / YELLOW / RED Early-Warning State Machine
   with Confounder Tagging and Multi-Session Persistence Filtering
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mean(values: List[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _std(values: List[float], floor: float = 0.0) -> float:
    if len(values) < 2:
        return max(floor, 0.0)
    mu = _mean(values)
    var = sum((x - mu) ** 2 for x in values) / (len(values) - 1)
    return max(floor, math.sqrt(var))


def compute_rmssd(rr_intervals_ms: List[float]) -> float:
    """
    Root Mean Square of Successive Differences (RMSSD) in milliseconds.
    Standard short-term parasympathetic HRV metric robust for 30s-180s windows.
    """
    if len(rr_intervals_ms) < 2:
        return 0.0
    diffs_sq = [
        (rr_intervals_ms[i + 1] - rr_intervals_ms[i]) ** 2
        for i in range(len(rr_intervals_ms) - 1)
    ]
    return round(math.sqrt(sum(diffs_sq) / len(diffs_sq)), 3)


def fit_exponential_recovery_rate(
    hr_recovery_bpm: List[float],
    target_rest_bpm: float,
    dt_sec: float = 1.0,
) -> float:
    """
    Fits first-order exponential post-drop heart rate recovery:
        HR(t) - HR_inf = (HR_peak - HR_inf) * exp(-k_rec * t)
    Returns recovery decay constant k_rec (1/sec). Higher k_rec = faster autonomic recovery.
    """
    if len(hr_recovery_bpm) < 3:
        return 0.0
    hr_inf = min(target_rest_bpm, min(hr_recovery_bpm) - 0.5)
    peak_excess = hr_recovery_bpm[0] - hr_inf
    if peak_excess <= 1.0:
        return 0.0

    # Ordinary least squares on ln((HR(t) - HR_inf) / (HR_peak - HR_inf)) = -k * t
    num = 0.0
    den = 0.0
    for idx, hr in enumerate(hr_recovery_bpm):
        t = idx * dt_sec
        excess = hr - hr_inf
        if excess <= 0.25:
            continue
        y = math.log(excess / peak_excess)
        num += t * (-y)
        den += t * t
    if den <= 0.0:
        return 0.0
    return round(max(0.0, num / den), 5)


def compute_breath_beat_coherence(
    hr_series_bpm: List[float],
    resp_series: Optional[List[float]] = None,
) -> float:
    """
    Computes normalized synchronization [0.0, 1.0] between respiratory phase
    and cardiac oscillation (respiratory sinus arrhythmia coherence).
    Falls back to smooth autocorrelation regularity if respiration trace is absent.
    """
    n = len(hr_series_bpm)
    if n < 4:
        return 0.0

    if resp_series is not None and len(resp_series) == n:
        mx = _mean(hr_series_bpm)
        my = _mean(resp_series)
        cov = sum((x - mx) * (y - my) for x, y in zip(hr_series_bpm, resp_series))
        sx = math.sqrt(sum((x - mx) ** 2 for x in hr_series_bpm))
        sy = math.sqrt(sum((y - my) ** 2 for y in resp_series))
        if sx == 0.0 or sy == 0.0:
            return 0.0
        # Map |Pearson r| in [0, 1]
        return round(min(1.0, max(0.0, abs(cov / (sx * sy)))), 4)

    # Lag-1 autocorrelation smoothness proxy when respiratory belt/sensor unavailable
    mu = _mean(hr_series_bpm)
    denom = sum((x - mu) ** 2 for x in hr_series_bpm)
    if denom == 0.0:
        return 1.0
    numer = sum(
        (hr_series_bpm[i] - mu) * (hr_series_bpm[i + 1] - mu)
        for i in range(n - 1)
    )
    return round(min(1.0, max(0.0, (numer / denom + 1.0) / 2.0)), 4)


@dataclass
class PhaseWindow:
    start_sec: float
    end_sec: float


@dataclass
class AnchorStimulus:
    """Standardized repeatable auditory (or cross-modal) anchor stimulus."""
    stimulus_id: str
    title: str
    duration_sec: float
    rest: PhaseWindow
    buildup: PhaseWindow
    drop_peak: PhaseWindow
    recovery: PhaseWindow
    modality: str = "musical_anchor"
    bpm_profile: str = "constant_crescendo_126bpm"
    sample_rate_hz: float = 1.0
    playback_spl_db: Optional[float] = 72.0
    isomorphic_pool_ids: List[str] = field(default_factory=list)

    def slice_phase(self, series: List[float], window: PhaseWindow) -> List[float]:
        start_idx = max(0, int(round(window.start_sec * self.sample_rate_hz)))
        end_idx = min(len(series), int(round(window.end_sec * self.sample_rate_hz)))
        return series[start_idx:end_idx]


@dataclass
class BiometricSession:
    """Raw timestamp-locked physiological telemetry captured during one Active Calibration Event."""
    session_id: str
    timestamp_utc: str
    stimulus_id: str
    hr_bpm: List[float]
    rr_buildup_ms: List[float]
    rr_drop_ms: List[float]
    gsr_us: List[float]
    resp_trace: Optional[List[float]] = None
    confounders: Dict[str, float] = field(default_factory=dict)
    # Example confounders: {"caffeine_mg": 0, "sleep_debt_hr": 0.0, "acute_illness": 0}


@dataclass
class SessionFeatures:
    """Extracted phase-segmented physiological signature for a single calibration run."""
    session_id: str
    rest_hr_bpm: float
    normalized_hr_delta: List[float]  # HR(t) - rest_hr_bpm (removes daily resting offset)
    buildup_hr_delta_bpm: float
    peak_hr_delta_bpm: float
    buildup_hrv_rmssd_ms: float
    drop_hrv_rmssd_ms: float
    drop_gsr_delta_us: float
    recovery_rate_k: float
    coherence_score: float


@dataclass
class HabituationModel:
    """
    Compensates for predictable neural desensitization over repeated exposures n:
        H(n) = asymptote_floor + (1 - asymptote_floor) * exp(-decay_beta * n)
    Separates expected familiarity attenuation from genuine physiological decay.
    """
    asymptote_floor: float = 0.85
    decay_beta: float = 0.08
    exposure_count: int = 0

    def expected_gain(self, exposure_n: int) -> float:
        n = max(0, exposure_n)
        return self.asymptote_floor + (1.0 - self.asymptote_floor) * math.exp(
            -self.decay_beta * n
        )


@dataclass
class GoldenBaseline:
    """Reference longitudinal physiological signature established during initial calibration."""
    profile_id: str
    calibration_sessions_count: int
    rest_hr_bpm: float
    mean_hr_delta_waveform: List[float]
    std_hr_delta_waveform: List[float]
    buildup_hrv_rmssd_ms: float
    drop_hrv_rmssd_ms: float
    drop_gsr_delta_us: float
    recovery_rate_k: float
    coherence_score: float
    profile_checksum: str = ""
    created_at_utc: str = field(default_factory=_utc_now_iso)

    def compute_checksum(self) -> str:
        payload = json.dumps(
            {
                "profile_id": self.profile_id,
                "calibration_sessions_count": self.calibration_sessions_count,
                "rest_hr_bpm": round(self.rest_hr_bpm, 4),
                "mean_hr_delta_waveform": [round(x, 4) for x in self.mean_hr_delta_waveform],
                "buildup_hrv_rmssd_ms": round(self.buildup_hrv_rmssd_ms, 4),
                "drop_hrv_rmssd_ms": round(self.drop_hrv_rmssd_ms, 4),
                "drop_gsr_delta_us": round(self.drop_gsr_delta_us, 4),
                "recovery_rate_k": round(self.recovery_rate_k, 5),
                "coherence_score": round(self.coherence_score, 4),
            },
            sort_keys=True,
        ).encode("utf-8")
        return "sha256:" + hashlib.sha256(payload).hexdigest()

    def verify_integrity(self) -> bool:
        return self.profile_checksum == self.compute_checksum()


@dataclass
class DeltaReport:
    """Longitudinal comparison output ("Engine Light" Biomarker Assessment)."""
    session_id: str
    exposure_index: int
    habituation_factor: float
    waveform_mean_z: float
    drop_hrv_delta_pct: float        # Negative = dampened HRV relative to expected baseline
    gsr_reactivity_delta_pct: float  # Negative = blunted sympathetic response
    recovery_rate_delta_pct: float   # Negative = slower cardiovascular recovery
    coherence_delta_pct: float
    composite_deviation_pct: float
    raw_status: str                  # GREEN | YELLOW | RED
    confirmed_status: str            # Persistence & confounder-aware status
    confounder_flagged: bool
    advisory: str


class AudioBioSyncEngine:
    """
    Core Active Calibration & Longitudinal Anomaly Detection Engine (SG-RD-001).
    """

    def __init__(
        self,
        stimulus: AnchorStimulus,
        habituation: Optional[HabituationModel] = None,
        green_max_pct: float = 5.0,
        yellow_min_pct: float = 15.0,
        red_min_pct: float = 30.0,
        consecutive_sessions_required: int = 2,
    ) -> None:
        self.stimulus = stimulus
        self.habituation = habituation or HabituationModel()
        self.green_max_pct = green_max_pct
        self.yellow_min_pct = yellow_min_pct
        self.red_min_pct = red_min_pct
        self.consecutive_sessions_required = consecutive_sessions_required
        self.baseline: Optional[GoldenBaseline] = None
        self.history: List[DeltaReport] = []

    def extract_features(self, session: BiometricSession) -> SessionFeatures:
        if session.stimulus_id != self.stimulus.stimulus_id and (
            session.stimulus_id not in self.stimulus.isomorphic_pool_ids
        ):
            raise ValueError(
                f"Stimulus mismatch: session uses {session.stimulus_id}, "
                f"expected {self.stimulus.stimulus_id} or isomorphic pool."
            )

        rest_hr = self.stimulus.slice_phase(session.hr_bpm, self.stimulus.rest)
        buildup_hr = self.stimulus.slice_phase(session.hr_bpm, self.stimulus.buildup)
        drop_hr = self.stimulus.slice_phase(session.hr_bpm, self.stimulus.drop_peak)
        recovery_hr = self.stimulus.slice_phase(session.hr_bpm, self.stimulus.recovery)

        rest_gsr = self.stimulus.slice_phase(session.gsr_us, self.stimulus.rest)
        drop_gsr = self.stimulus.slice_phase(session.gsr_us, self.stimulus.drop_peak)

        rest_hr_mean = _mean(rest_hr) if rest_hr else _mean(session.hr_bpm[:5])
        norm_hr = [round(x - rest_hr_mean, 4) for x in session.hr_bpm]

        buildup_delta = round(_mean(buildup_hr) - rest_hr_mean, 4) if buildup_hr else 0.0
        peak_delta = round(max(drop_hr) - rest_hr_mean, 4) if drop_hr else 0.0

        rest_gsr_mean = _mean(rest_gsr) if rest_gsr else (session.gsr_us[0] if session.gsr_us else 0.0)
        drop_gsr_delta = round((max(drop_gsr) - rest_gsr_mean) if drop_gsr else 0.0, 4)

        dt = 1.0 / self.stimulus.sample_rate_hz
        k_rec = fit_exponential_recovery_rate(recovery_hr, rest_hr_mean, dt_sec=dt)
        coherence = compute_breath_beat_coherence(session.hr_bpm, session.resp_trace)

        return SessionFeatures(
            session_id=session.session_id,
            rest_hr_bpm=round(rest_hr_mean, 3),
            normalized_hr_delta=norm_hr,
            buildup_hr_delta_bpm=buildup_delta,
            peak_hr_delta_bpm=peak_delta,
            buildup_hrv_rmssd_ms=compute_rmssd(session.rr_buildup_ms),
            drop_hrv_rmssd_ms=compute_rmssd(session.rr_drop_ms),
            drop_gsr_delta_us=drop_gsr_delta,
            recovery_rate_k=k_rec,
            coherence_score=coherence,
        )

    def build_golden_baseline(
        self,
        profile_id: str,
        calibration_sessions: List[BiometricSession],
    ) -> GoldenBaseline:
        """Step 1 (Year 0 / Calibration): Aggregate one or more baseline sessions into the Golden Baseline."""
        if not calibration_sessions:
            raise ValueError("At least one calibration session is required.")

        feats = [self.extract_features(s) for s in calibration_sessions]
        min_len = min(len(f.normalized_hr_delta) for f in feats)

        mean_wave: List[float] = []
        std_wave: List[float] = []
        for t in range(min_len):
            col = [f.normalized_hr_delta[t] for f in feats]
            mean_wave.append(round(_mean(col), 4))
            std_wave.append(round(_std(col, floor=1.5), 4))

        baseline = GoldenBaseline(
            profile_id=profile_id,
            calibration_sessions_count=len(feats),
            rest_hr_bpm=round(_mean([f.rest_hr_bpm for f in feats]), 3),
            mean_hr_delta_waveform=mean_wave,
            std_hr_delta_waveform=std_wave,
            buildup_hrv_rmssd_ms=round(_mean([f.buildup_hrv_rmssd_ms for f in feats]), 3),
            drop_hrv_rmssd_ms=round(_mean([f.drop_hrv_rmssd_ms for f in feats]), 3),
            drop_gsr_delta_us=round(_mean([f.drop_gsr_delta_us for f in feats]), 4),
            recovery_rate_k=round(_mean([f.recovery_rate_k for f in feats]), 5),
            coherence_score=round(_mean([f.coherence_score for f in feats]), 4),
        )
        baseline.profile_checksum = baseline.compute_checksum()
        self.baseline = baseline
        self.habituation.exposure_count = len(feats)
        return baseline

    @staticmethod
    def _has_acute_confounder(confounders: Dict[str, float]) -> bool:
        if not confounders:
            return False
        return (
            confounders.get("acute_illness", 0) >= 1
            or confounders.get("caffeine_mg", 0) >= 250
            or confounders.get("sleep_debt_hr", 0) >= 3.0
        )

    def evaluate_session(
        self,
        session: BiometricSession,
        use_isomorphic_fresh_track: bool = False,
    ) -> DeltaReport:
        """Steps 2-3 (Longitudinal Check & Delta Analysis): Compare new session against Golden Baseline."""
        if self.baseline is None:
            raise RuntimeError("Golden Baseline must be established before evaluating longitudinal sessions.")
        if not self.baseline.verify_integrity():
            raise ValueError("Golden Baseline SHA-256 integrity check failed.")

        feat = self.extract_features(session)
        self.habituation.exposure_count += 1
        exposure_idx = self.habituation.exposure_count

        # Habituation factor applies to stimulus-evoked autonomic reactivity (HR delta & GSR),
        # NOT to fundamental cardiovascular recovery constant k_rec (which reflects vascular/vagal resilience).
        # Using a fresh isomorphic track resets familiarity gain toward 1.0.
        h_factor = 1.0 if use_isomorphic_fresh_track else self.habituation.expected_gain(exposure_idx)

        # 1. Timestamp-aligned waveform Z-deviation (habituation-adjusted expected HR delta)
        n_pts = min(len(feat.normalized_hr_delta), len(self.baseline.mean_hr_delta_waveform))
        z_vals = []
        for t in range(n_pts):
            expected_hr = self.baseline.mean_hr_delta_waveform[t] * h_factor
            sigma = max(1.5, self.baseline.std_hr_delta_waveform[t])
            z_vals.append(abs(feat.normalized_hr_delta[t] - expected_hr) / sigma)
        waveform_mean_z = round(_mean(z_vals), 3)

        # 2. Signed percentage deltas (negative indicates decay/dampening relative to Golden Baseline)
        exp_drop_hrv = max(1e-6, self.baseline.drop_hrv_rmssd_ms)
        drop_hrv_delta_pct = round(((feat.drop_hrv_rmssd_ms - exp_drop_hrv) / exp_drop_hrv) * 100.0, 2)

        exp_gsr = max(1e-6, self.baseline.drop_gsr_delta_us * h_factor)
        gsr_delta_pct = round(((feat.drop_gsr_delta_us - exp_gsr) / exp_gsr) * 100.0, 2)

        exp_k = max(1e-6, self.baseline.recovery_rate_k)
        rec_delta_pct = round(((feat.recovery_rate_k - exp_k) / exp_k) * 100.0, 2)

        exp_coh = max(1e-6, self.baseline.coherence_score)
        coh_delta_pct = round(((feat.coherence_score - exp_coh) / exp_coh) * 100.0, 2)

        # 3. Composite decay magnitude (weighted toward recovery decay and HRV dampening)
        decay_rec = max(0.0, -rec_delta_pct)
        decay_hrv = max(0.0, -drop_hrv_delta_pct)
        decay_gsr = max(0.0, -gsr_delta_pct)
        decay_coh = max(0.0, -coh_delta_pct)
        composite_pct = round(
            0.40 * decay_rec + 0.30 * decay_hrv + 0.15 * decay_gsr + 0.15 * decay_coh,
            2,
        )

        # 4. Raw "Engine Light" classification
        if (
            decay_rec >= self.red_min_pct
            or composite_pct >= self.red_min_pct
            or waveform_mean_z >= 3.0
        ):
            raw_status = "RED"
        elif (
            decay_rec >= self.yellow_min_pct
            or decay_hrv >= 20.0
            or composite_pct >= self.yellow_min_pct
            or waveform_mean_z >= 1.8
        ):
            raw_status = "YELLOW"
        elif composite_pct <= self.green_max_pct and waveform_mean_z < 1.2:
            raw_status = "GREEN"
        else:
            raw_status = "GREEN"  # Mild drift zone (5%-15%); tracked without alarm

        # 5. Confounder filter & multi-session persistence logic
        confounded = self._has_acute_confounder(session.confounders)
        if confounded and raw_status in ("YELLOW", "RED"):
            confirmed_status = "CONFOUNDED_RETEST"
            advisory = (
                "Deviation detected during acute confounder window (caffeine/sleep debt/illness). "
                "Flagged as non-baseline; schedule a clean re-calibration check."
            )
        elif raw_status == "GREEN":
            confirmed_status = "GREEN"
            advisory = "Autonomic response and recovery slope match Golden Baseline within normal tolerance."
        else:
            # Check persistence over prior unconfounded sessions
            prior_non_green = 0
            for prev in reversed(self.history):
                if prev.confounder_flagged:
                    continue
                if prev.raw_status in ("YELLOW", "RED"):
                    prior_non_green += 1
                else:
                    break
            streak = prior_non_green + 1
            if streak >= self.consecutive_sessions_required:
                confirmed_status = raw_status
                if raw_status == "RED":
                    advisory = (
                        "Persistent RED biomarker: sustained delayed recovery or multi-metric autonomic "
                        "divergence across consecutive clean checks. Non-diagnostic wellness alert — "
                        "consider professional cardiovascular/autonomic evaluation."
                    )
                else:
                    advisory = (
                        "Persistent YELLOW biomarker: measurable autonomic dampening or reduced recovery "
                        "efficiency across consecutive checks. Review recovery load, sleep, and conditioning."
                    )
            else:
                confirmed_status = f"PENDING_{raw_status}"
                advisory = (
                    f"Single-session {raw_status} shift detected ({streak}/{self.consecutive_sessions_required} "
                    "required for confirmed longitudinal trend). Re-test in 48-72h under clean baseline conditions."
                )

        report = DeltaReport(
            session_id=session.session_id,
            exposure_index=exposure_idx,
            habituation_factor=round(h_factor, 4),
            waveform_mean_z=waveform_mean_z,
            drop_hrv_delta_pct=drop_hrv_delta_pct,
            gsr_reactivity_delta_pct=gsr_delta_pct,
            recovery_rate_delta_pct=rec_delta_pct,
            coherence_delta_pct=coh_delta_pct,
            composite_deviation_pct=composite_pct,
            raw_status=raw_status,
            confirmed_status=confirmed_status,
            confounder_flagged=confounded,
            advisory=advisory,
        )
        self.history.append(report)
        return report


def generate_synthetic_session(
    session_id: str,
    stimulus: AnchorStimulus,
    rest_hr: float = 62.0,
    peak_elevation: float = 24.0,
    recovery_k: float = 0.045,
    drop_rmssd_ms: float = 55.0,
    gsr_peak_delta: float = 2.4,
    confounders: Optional[Dict[str, float]] = None,
) -> BiometricSession:
    """Deterministic physiological waveform generator for testing and demonstration."""
    total_sec = int(stimulus.duration_sec)
    hr_series: List[float] = []
    gsr_series: List[float] = []
    resp_series: List[float] = []

    b_start, b_end = stimulus.buildup.start_sec, stimulus.buildup.end_sec
    d_start, d_end = stimulus.drop_peak.start_sec, stimulus.drop_peak.end_sec
    r_start = stimulus.recovery.start_sec

    for t in range(total_sec):
        breath = math.sin(2.0 * math.pi * t / 10.0)
        resp_series.append(round(breath, 4))
        if t < b_start:
            hr = rest_hr + 0.6 * breath
            gsr = 3.0
        elif t < b_end:
            frac = (t - b_start) / max(1.0, (b_end - b_start))
            hr = rest_hr + peak_elevation * (frac**1.3) + 0.8 * breath
            gsr = 3.0 + 0.6 * gsr_peak_delta * frac
        elif t < d_end:
            hr = rest_hr + peak_elevation + 0.5 * breath
            gsr = 3.0 + gsr_peak_delta
        else:
            dt_rec = t - r_start
            hr = rest_hr + peak_elevation * math.exp(-recovery_k * dt_rec) + 0.6 * breath
            gsr = 3.0 + gsr_peak_delta * math.exp(-0.04 * dt_rec)
        hr_series.append(round(hr, 3))
        gsr_series.append(round(gsr, 3))

    # Build deterministic R-R interval series whose exact RMSSD equals target drop_rmssd_ms
    rr_buildup = [820.0 + ((-1) ** i) * (drop_rmssd_ms * 0.45) for i in range(40)]
    rr_drop = [750.0 + ((-1) ** i) * (drop_rmssd_ms / 2.0) for i in range(40)]

    return BiometricSession(
        session_id=session_id,
        timestamp_utc=_utc_now_iso(),
        stimulus_id=stimulus.stimulus_id,
        hr_bpm=hr_series,
        rr_buildup_ms=rr_buildup,
        rr_drop_ms=rr_drop,
        gsr_us=gsr_series,
        resp_trace=resp_series,
        confounders=confounders or {},
    )


if __name__ == "__main__":
    anchor = AnchorStimulus(
        stimulus_id="ANCHOR_OPUS_240S_V1",
        title="Standardized Crescendo Anchor (4:00)",
        duration_sec=240.0,
        rest=PhaseWindow(0.0, 30.0),
        buildup=PhaseWindow(30.0, 120.0),
        drop_peak=PhaseWindow(120.0, 150.0),
        recovery=PhaseWindow(150.0, 240.0),
    )

    engine = AudioBioSyncEngine(anchor, consecutive_sessions_required=2)

    # Year 0: Establish Golden Baseline from 3 clean sessions
    cal_sessions = [
        generate_synthetic_session(f"Y0-CAL-{i}", anchor, rest_hr=61.0 + i * 0.5)
        for i in range(3)
    ]
    baseline = engine.build_golden_baseline("PROFILE-SG-001", cal_sessions)
    print("=== Golden Baseline Established ===")
    print(f"Checksum: {baseline.profile_checksum}")
    print(
        f"Rest HR: {baseline.rest_hr_bpm} bpm | Drop RMSSD: {baseline.drop_hrv_rmssd_ms} ms | "
        f"Recovery k: {baseline.recovery_rate_k}/s | GSR Delta: {baseline.drop_gsr_delta_us} uS"
    )

    # Year 1: Healthy response (GREEN)
    r_y1 = engine.evaluate_session(
        generate_synthetic_session("Y1-Q1", anchor, rest_hr=63.0, peak_elevation=22.5, recovery_k=0.044, drop_rmssd_ms=54.0, gsr_peak_delta=2.2)
    )
    print("\n=== Year 1 Check ===")
    print(f"Status: {r_y1.confirmed_status} | Composite Decay: {r_y1.composite_deviation_pct}% | Recovery Delta: {r_y1.recovery_rate_delta_pct}%")

    # Year 3: Early cardiovascular efficiency decay (20% slower recovery + 22% HRV dampening across 2 checks -> YELLOW)
    r_y3_a = engine.evaluate_session(
        generate_synthetic_session("Y3-Q1-A", anchor, recovery_k=0.036, drop_rmssd_ms=43.0, gsr_peak_delta=1.8)
    )
    r_y3_b = engine.evaluate_session(
        generate_synthetic_session("Y3-Q1-B", anchor, recovery_k=0.035, drop_rmssd_ms=42.0, gsr_peak_delta=1.7)
    )
    print("\n=== Year 3 Longitudinal Drift ===")
    print(f"Check 1: {r_y3_a.confirmed_status} | Check 2: {r_y3_b.confirmed_status} | Recovery Delta: {r_y3_b.recovery_rate_delta_pct}% | HRV Delta: {r_y3_b.drop_hrv_delta_pct}%")

    # Year 5: Severe delayed recovery (RED)
    r_y5 = engine.evaluate_session(
        generate_synthetic_session("Y5-Q1", anchor, recovery_k=0.020, drop_rmssd_ms=32.0, gsr_peak_delta=1.2)
    )
    print("\n=== Year 5 Critical Drift ===")
    print(f"Status: {r_y5.confirmed_status} | Composite Decay: {r_y5.composite_deviation_pct}% | Recovery Delta: {r_y5.recovery_rate_delta_pct}%")
