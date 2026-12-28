"""Check the Warm Bass biquads against the agreed curve."""

import unittest

from gstone_light_eq.biquad import band_sections, cascade_db
from gstone_light_eq.chain import COMPRESSOR_URI, LIMITER_URI, SINK_NAME, eq_sections, render_conf
from gstone_light_eq.preset import (
    BASE_BANDS,
    EQ_OUTPUT_DB,
    LIMITER_RELEASE_MS,
    Preset,
    balance_gains,
)


RATE = 48000


class BiquadTests(unittest.TestCase):
    def _band(self, index):
        band = BASE_BANDS[index]
        return band_sections(
            band["type"], band["frequency"], band["q"], band["gain_db"], band["slope"], RATE
        )

    def test_poles_are_stable(self):
        for _name, section in eq_sections(Preset(), RATE):
            for radius in section.pole_radii():
                self.assertLess(radius, 1.0)

    def test_highpass_cuts_below_30(self):
        highpass = self._band(0)
        self.assertLess(cascade_db(highpass, 15.0, RATE), -18.0)
        self.assertGreater(cascade_db(highpass, 200.0, RATE), -1.0)

    def test_bells_hit_their_gains(self):
        self.assertAlmostEqual(cascade_db(self._band(1), 55.0, RATE), 4.0, delta=0.05)
        self.assertAlmostEqual(cascade_db(self._band(3), 300.0, RATE), -2.0, delta=0.05)
        self.assertAlmostEqual(cascade_db(self._band(4), 3000.0, RATE), -2.0, delta=0.05)

    def test_shelves_reach_their_gains(self):
        self.assertAlmostEqual(cascade_db(self._band(2), 20.0, RATE), 5.0, delta=0.15)
        self.assertAlmostEqual(cascade_db(self._band(5), 16000.0, RATE), -5.0, delta=0.2)

    def test_one_band_moves_without_lifting_the_high_shelf(self):
        lifted = Preset(gains_db=(6.0, 5.0, -2.0, -2.0, -5.0))
        base_low = cascade_db([s for _n, s in eq_sections(Preset(), RATE)], 55.0, RATE)
        low = cascade_db([s for _n, s in eq_sections(lifted, RATE)], 55.0, RATE)
        self.assertGreater(low, base_low + 1.0)
        base_high = cascade_db([s for _n, s in eq_sections(Preset(), RATE)], 16000.0, RATE)
        high = cascade_db([s for _n, s in eq_sections(lifted, RATE)], 16000.0, RATE)
        self.assertAlmostEqual(base_high, high, delta=0.05)

    def test_two_highpass_sections(self):
        names = [name for name, _s in eq_sections(Preset(), RATE)]
        self.assertEqual(names[:2], ["eq0_0", "eq0_1"])
        self.assertEqual(len(names), 7)


class ChainTests(unittest.TestCase):
    def test_conf_has_exact_pieces(self):
        text = render_conf(Preset(), "some_sink")
        self.assertEqual(text.count("label = bq_raw"), 14)
        self.assertIn(SINK_NAME, text)
        self.assertIn(COMPRESSOR_URI, text)
        self.assertIn(LIMITER_URI, text)
        self.assertIn("target.object = \"some_sink\"", text)
        self.assertIn(f'"rt" = {LIMITER_RELEASE_MS:.10g}', text)
        self.assertIn("shpf", text)
        self.assertNotIn("label = bq_peaking", text)

    def test_output_gain_is_minus_6(self):
        text = render_conf(Preset(), None)
        from gstone_light_eq.biquad import db_to_linear

        gain = f"{db_to_linear(EQ_OUTPUT_DB):.10g}"
        self.assertIn(f'"Gain 1" = {gain}', text)

    def test_balance_center_is_unity(self):
        self.assertEqual(balance_gains(0.0), (1.0, 1.0))
        self.assertEqual(balance_gains(1.0), (0.0, 1.0))
        self.assertEqual(balance_gains(-1.0), (1.0, 0.0))

    def test_no_target_until_asked(self):
        text = render_conf(Preset(), None)
        self.assertNotIn("target.object =", text)

    def test_display_name_and_thresholds(self):
        from gstone_light_eq.biquad import db_to_linear
        from gstone_light_eq.chain import compressor_control

        text = render_conf(Preset(), None)
        self.assertIn('media.name = "gStone Sound Equaliser"', text)
        self.assertIn('node.name = "gstone_light_eq_sink"', text)
        self.assertIn('node.name = "gstone_light_eq_output"', text)
        self.assertIn(f'"al" = {db_to_linear(-18.0):.10g}', text)
        late = Preset(name="Late Night", gains_db=(1.0, 1.0, 0.0, -1.0, -2.0), comp_threshold_db=-22.0)
        late_text = render_conf(late, "phones")
        self.assertIn(f'"al" = {db_to_linear(-22.0):.10g}', late_text)
        self.assertIn(f'"Gain 1" = {db_to_linear(EQ_OUTPUT_DB):.10g}', late_text)
        name, value = compressor_control(late)
        self.assertEqual(name, "comp:al")
        self.assertAlmostEqual(value, db_to_linear(-22.0))

    def test_band_gain_stops_at_plus_6(self):
        loud = Preset(gains_db=(9.0, 0.0, 0.0, 0.0, 0.0))
        capped = Preset(gains_db=(6.0, 0.0, 0.0, 0.0, 0.0))
        self.assertEqual(eq_sections(loud, RATE), eq_sections(capped, RATE))


if __name__ == "__main__":
    unittest.main()
