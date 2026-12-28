"""Follow decisions and live control values. These tests do not touch the sound path."""

import unittest

from gstone_light_eq.chain import live_controls
from gstone_light_eq.engine import _params_text
from gstone_light_eq.follow import (
    Plan,
    SinkInfo,
    StreamInfo,
    decide,
    hardware_behind_easyeffects,
    is_our_stream,
    parse_short_sinks,
    parse_sink_inputs,
    should_pull,
    should_take_sound_at_login,
    skip_repeated_easyeffects_grab,
)
from gstone_light_eq.preset import Preset


LINKS = """\
speaker_out:playback_FL
  |<- ee_soe_output_level:output_FL
speaker_out:playback_FR
  |-> somewhere:monitor_FL
ee_soe_output_level:output_FR
  |-> speaker_out:playback_FR
gstone_light_eq_sink:playback_FL
  |<- ee_soe_output_level:output_FL
"""


class FollowTests(unittest.TestCase):
    def test_new_connection_is_followed(self):
        sinks = [SinkInfo("old_out"), SinkInfo("new_out", running=True)]
        plan = decide("new_out", sinks, "old_out", "old_out", "old_out", None)
        self.assertEqual(plan, Plan("follow", "new_out"))

    def test_manual_choice_is_followed(self):
        sinks = [SinkInfo("desk"), SinkInfo("phones", description="Phones")]
        plan = decide("phones", sinks, "desk", "desk", "desk", None)
        self.assertEqual(plan, Plan("follow", "phones"))

    def test_steady_when_already_there(self):
        sinks = [SinkInfo("phones")]
        plan = decide("gstone_light_eq_sink", sinks, "phones", "phones", "phones", None)
        self.assertEqual(plan, Plan("steady", "phones"))

    def test_repairs_output_that_landed_on_us(self):
        sinks = [SinkInfo("phones"), SinkInfo("gstone_light_eq_sink")]
        plan = decide("gstone_light_eq_sink", sinks, "gstone_light_eq_sink", "phones", "phones", None)
        self.assertEqual(plan, Plan("repair", "phones"))

    def test_does_not_target_easyeffects_or_itself(self):
        sinks = [
            SinkInfo("easyeffects_sink"),
            SinkInfo("gstone_light_eq_sink"),
            SinkInfo("phones"),
        ]
        plan = decide("easyeffects_sink", sinks, "phones", "phones", "phones", None)
        self.assertEqual(plan.action, "steady")
        self.assertNotIn(plan.target, ("easyeffects_sink", "gstone_light_eq_sink"))

    def test_follows_hardware_behind_easyeffects(self):
        sinks = [SinkInfo("easyeffects_sink"), SinkInfo("phones"), SinkInfo("speakers")]
        plan = decide("easyeffects_sink", sinks, "speakers", "speakers", "speakers", "phones")
        self.assertEqual(plan, Plan("follow", "phones"))

    def test_fallback_uses_saved_output(self):
        sinks = [SinkInfo("saved_out"), SinkInfo("other", running=True), SinkInfo("gstone_light_eq_sink")]
        plan = decide("gstone_light_eq_sink", sinks, "", "missing", "saved_out", None)
        self.assertEqual(plan, Plan("fallback", "saved_out"))

    def test_fallback_uses_a_running_output(self):
        sinks = [SinkInfo("idle_out"), SinkInfo("live_out", running=True)]
        plan = decide("", sinks, "", "missing", "also_missing", None)
        self.assertEqual(plan, Plan("fallback", "live_out"))

    def test_lost_when_nothing_real_remains(self):
        sinks = [SinkInfo("gstone_light_eq_sink"), SinkInfo("easyeffects_sink")]
        plan = decide("gstone_light_eq_sink", sinks, "", "missing", "missing", None)
        self.assertEqual(plan, Plan("lost", ""))

    def test_login_leaves_easyeffects_alone(self):
        self.assertFalse(should_take_sound_at_login(""))
        self.assertFalse(should_take_sound_at_login("easyeffects_sink"))
        self.assertTrue(should_take_sound_at_login("phones"))

    def test_easyeffects_is_not_grabbed_twice(self):
        self.assertFalse(skip_repeated_easyeffects_grab("easyeffects_sink", 0))
        self.assertTrue(skip_repeated_easyeffects_grab("easyeffects_sink", 1))
        self.assertFalse(skip_repeated_easyeffects_grab("phones", 3))

    def test_link_list_finds_hardware(self):
        names = {"speaker_out", "gstone_light_eq_sink", "easyeffects_sink"}
        self.assertEqual(hardware_behind_easyeffects(LINKS, names), "speaker_out")

    def test_parse_inputs_and_skip_easyeffects(self):
        indexes = parse_short_sinks("10\tphones\tmodule\ts16\tRUNNING\n")
        text = """Sink Input #7
        Sink: 10
                node.name = "gstone_light_eq_output"
                media.name = "Light EQ"
Sink Input #8
        Sink: 10
                node.name = "ee_soe_output_level"
                media.name = "Easy Effects"
Sink Input #9
        Sink: 10
                node.name = "player"
                media.name = "Player"
"""
        streams = parse_sink_inputs(text, indexes)
        self.assertEqual([stream.sink for stream in streams], ["phones", "phones", "phones"])
        pulled = [stream.node_name for stream in streams if should_pull(stream)]
        self.assertEqual(pulled, ["player"])
        ours = StreamInfo("7", "phones", "gstone_light_eq_output", "gStone Sound Equaliser")
        previous = StreamInfo("7", "phones", "other", "Light EQ")
        legacy = StreamInfo("7", "phones", "other", "gStone Light EQ")
        self.assertTrue(is_our_stream(ours))
        self.assertTrue(is_our_stream(previous))
        self.assertTrue(is_our_stream(legacy))
        self.assertFalse(should_pull(ours))
        self.assertFalse(should_pull(previous))
        self.assertFalse(should_pull(legacy))


class ControlTests(unittest.TestCase):
    def test_warm_bass_controls_fit_the_ports(self):
        pairs = live_controls(Preset(), 48000)
        names = [name for name, _value in pairs]
        self.assertIn("eq0_0_l:b0", names)
        self.assertIn("eq0_1_r:a2", names)
        self.assertIn("lim_out_l:Gain 1", names)
        self.assertIn("lim_out_r:Gain 1", names)
        self.assertEqual(len(pairs), 86)
        for _name, value in pairs:
            self.assertGreaterEqual(value, -10.0)
            self.assertLessEqual(value, 10.0)

    def test_slider_extremes_fit_the_ports(self):
        preset = Preset(gains_db=(6.0, 6.0, -12.0, -12.0, 6.0), balance=1.0)
        for _name, value in live_controls(preset, 48000):
            self.assertGreaterEqual(value, -10.0)
            self.assertLessEqual(value, 10.0)

    def test_params_use_node_port_names(self):
        text = _params_text([("eq0_0_l:b0", 0.5), ("lim_out_l:Gain 1", 1.0)])
        self.assertIn('"eq0_0_l:b0"', text)
        self.assertIn('"lim_out_l:Gain 1"', text)
        self.assertTrue(text.startswith("{ params = [ "))


if __name__ == "__main__":
    unittest.main()
