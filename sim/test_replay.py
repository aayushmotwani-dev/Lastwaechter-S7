import unittest

import peak
import plant
import replay


def at(h, m, s=0):
    return h * 3600 + m * 60 + s


class ReplayTest(unittest.TestCase):
    """The panel of sim/replay.py against the Auto run of plant.run_day."""

    @classmethod
    def setUpClass(cls):
        seconds = []
        plant.run_day(peak.MODE_AUTO, seconds=seconds)
        cls.day = seconds[-86401:-1]            # index = second of the day

    def states(self, t):
        return {name: word for name, _, word, _ in replay.panel_data(self.day[t])["loads"]}

    def test_frames_cover_the_morning_evenly(self):
        ts = replay.frame_times()
        self.assertEqual(len(ts), 690)
        self.assertEqual((ts[0], ts[-1]), (at(5, 30), at(12, 59, 59)))
        self.assertLessEqual({b - a for a, b in zip(ts, ts[1:])}, {39, 40})

    def test_first_sheds_of_the_morning_peak(self):
        # 07:30:00 WB1, 07:30:10 heat pump, 07:30:25 compressor; car 2 comes at 08:00
        self.assertEqual(self.states(at(7, 30, 50)),
                         {"WB1": "SHED", "WB2": "IDLE", "Heat pump": "SHED",
                          "Compressor": "SHED"})
        self.assertEqual(replay.panel_data(self.day[at(7, 30, 50)])["shed_count"], 6)

    def test_14a_window(self):
        pd = replay.panel_data(self.day[at(10, 14, 46)])
        self.assertTrue(pd["dim"])
        self.assertEqual(self.states(at(10, 14, 46)),
                         {"WB1": "§14a LIMITED", "WB2": "§14a LIMITED",
                          "Heat pump": "§14a LIMITED", "Compressor": "RUN"})
        self.assertEqual([d for n, _, _, d in pd["loads"][:2]], ["6 A", "6 A"])
        self.assertFalse(replay.panel_data(self.day[at(10, 30, 0)])["dim"])

    def test_compressor_forced_on_when_pressure_low(self):
        self.assertEqual(self.states(at(7, 20, 16))["Compressor"], "FORCED ON")
        self.assertEqual(self.states(at(7, 20, 17))["Compressor"], "RUN")

    def test_average_so_far_is_the_mean_of_the_interval_seconds(self):
        for t in (at(8, 7, 30), at(10, 14, 46), at(12, 59, 59)):
            start = t - t % 900
            mean = sum(self.day[s]["p_kw"] for s in range(start + 1, t + 1)) / (t - start)
            pd = replay.panel_data(self.day[t])
            self.assertAlmostEqual(pd["avg_kw"], mean, places=2)
            self.assertEqual(pd["interval"], f"{replay.hms(start)[:5]}-"
                                             f"{replay.hms(start + 900)[:5]}")

    def test_shed_count_ends_at_the_day_total(self):
        self.assertEqual(replay.panel_data(self.day[at(12, 59, 59)])["shed_count"], 37)


if __name__ == "__main__":
    unittest.main()
