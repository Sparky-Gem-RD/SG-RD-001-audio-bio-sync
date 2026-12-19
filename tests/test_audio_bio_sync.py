"""Unit tests for SG-RD-001 Audio-Bio Sync (Active Calibration Protocol)."""

import unittest
from src.audio_bio_sync import (
    AnchorStimulus,
    AudioBioSyncEngine,
    HabituationModel,
    PhaseWindow,
    compute_rmssd,
    fit_exponential_recovery_rate,
    generate_synthetic_session,
)


class TestAudioBioSyncProtocol(unittest.TestCase):
    def setUp(self) -> None:
        self.anchor = AnchorStimulus(
            stimulus_id="ANCHOR_TEST_240S",
            title="Test Anchor",
            duration_sec=240.0,
            rest=PhaseWindow(0.0, 30.0),
            buildup=PhaseWindow(30.0, 120.0),
            drop_peak=PhaseWindow(120.0, 150.0),
            recovery=PhaseWindow(150.0, 240.0),
            isomorphic_pool_ids=["ANCHOR_ISO_ALT_240S"],
        )
        self.engine = AudioBioSyncEngine(
            self.anchor,
            habituation=HabituationModel(asymptote_floor=0.85, decay_beta=0.10),
            consecutive_sessions_required=2,
        )
        cal = [
            generate_synthetic_session(f"CAL-{i}", self.anchor, rest_hr=60.0 + i)
            for i in range(3)
        ]
        self.baseline = self.engine.build_golden_baseline("TEST-PROFILE", cal)

    def test_rmssd_exact_calculation(self) -> None:
        # Alternating +/- 25ms -> successive differences are +/- 50ms -> RMSSD = 50.0ms
        rr = [800.0 + ((-1) ** i) * 25.0 for i in range(20)]
        self.assertAlmostEqual(compute_rmssd(rr), 50.0, places=2)

    def test_exponential_recovery_fit_accuracy(self) -> None:
        true_k = 0.04
        rest = 60.0
        series = [rest + 25.0 * (2.718281828459045 ** (-true_k * t)) for t in range(60)]
        est_k = fit_exponential_recovery_rate(series, rest, dt_sec=1.0)
        self.assertAlmostEqual(est_k, true_k, places=3)

    def test_baseline_integrity_and_tamper_detection(self) -> None:
        self.assertTrue(self.baseline.verify_integrity())
        self.baseline.recovery_rate_k = 0.999
        self.assertFalse(self.baseline.verify_integrity())
        with self.assertRaises(ValueError):
            self.engine.evaluate_session(generate_synthetic_session("S1", self.anchor))

    def test_rest_offset_normalization_ignores_benign_daily_shift(self) -> None:
        # Resting HR shifted +8 bpm, but autonomic elevation, HRV, and recovery k match baseline
        s = generate_synthetic_session("SHIFT-OK", self.anchor, rest_hr=69.0)
        rep = self.engine.evaluate_session(s, use_isomorphic_fresh_track=True)
        self.assertEqual(rep.confirmed_status, "GREEN")
        self.assertLessEqual(rep.composite_deviation_pct, 5.0)

    def test_habituation_compensation_prevents_false_yellow(self) -> None:
        # Simulate 15 exposures so expected habituation gain approaches ~0.88
        self.engine.habituation.exposure_count = 14
        h = self.engine.habituation.expected_gain(15)
        # Reactivity drops purely by expected familiarity factor h, while recovery k stays intact
        s = generate_synthetic_session(
            "HABIT-OK",
            self.anchor,
            peak_elevation=24.0 * h,
            gsr_peak_delta=2.4 * h,
            recovery_k=0.045,
            drop_rmssd_ms=55.0,
        )
        rep = self.engine.evaluate_session(s)
        self.assertEqual(rep.confirmed_status, "GREEN")

    def test_yellow_and_red_persistence_and_confounder_filtering(self) -> None:
        # Confounded session (high caffeine) should NOT confirm YELLOW/RED
        s_caf = generate_synthetic_session(
            "CAF-SPIKE",
            self.anchor,
            recovery_k=0.025,
            drop_rmssd_ms=35.0,
            confounders={"caffeine_mg": 350},
        )
        rep_caf = self.engine.evaluate_session(s_caf)
        self.assertEqual(rep_caf.confirmed_status, "CONFOUNDED_RETEST")
        self.assertTrue(rep_caf.confounder_flagged)

        # First clean YELLOW -> PENDING_YELLOW
        s_y1 = generate_synthetic_session("Y-1", self.anchor, recovery_k=0.036, drop_rmssd_ms=42.0)
        rep_y1 = self.engine.evaluate_session(s_y1)
        self.assertEqual(rep_y1.confirmed_status, "PENDING_YELLOW")

        # Second consecutive clean YELLOW -> confirmed YELLOW
        s_y2 = generate_synthetic_session("Y-2", self.anchor, recovery_k=0.035, drop_rmssd_ms=41.0)
        rep_y2 = self.engine.evaluate_session(s_y2)
        self.assertEqual(rep_y2.confirmed_status, "YELLOW")

        # Third clean session degrades severely -> confirmed RED immediately (streak >= 2)
        s_red = generate_synthetic_session("R-1", self.anchor, recovery_k=0.020, drop_rmssd_ms=30.0)
        rep_red = self.engine.evaluate_session(s_red)
        self.assertEqual(rep_red.confirmed_status, "RED")

    def test_isomorphic_pool_stimulus_accepted(self) -> None:
        s = generate_synthetic_session("ISO-1", self.anchor)
        s.stimulus_id = "ANCHOR_ISO_ALT_240S"
        rep = self.engine.evaluate_session(s, use_isomorphic_fresh_track=True)
        self.assertEqual(rep.habituation_factor, 1.0)
        self.assertEqual(rep.confirmed_status, "GREEN")


if __name__ == "__main__":
    unittest.main()
