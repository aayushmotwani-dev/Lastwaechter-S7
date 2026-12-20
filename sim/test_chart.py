import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import chart

NS = "{http://www.w3.org/2000/svg}"


class ChartTest(unittest.TestCase):
    """chart.py on the plant.py day: valid SVG, the right numbers, nothing outside the card."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.data = chart.write(tmp)
            cls.day = ET.parse(Path(tmp) / "day.svg").getroot()
            cls.iv = ET.parse(Path(tmp) / "intervals.svg").getroot()

    def test_day_title_states_the_peak_cut(self):
        self.assertEqual(self.day.find(NS + "title").text, "Peak cut from 160.4 kW to 140.9 kW")

    def test_day_marks_every_shed_event(self):
        ticks = [e for e in self.day.iter(NS + "line") if e.get("class") == "shed"]
        self.assertEqual(len(ticks), 37)      # plant.py prints 37 shed events for Auto
        texts = [e.text for e in self.day.iter(NS + "text")]
        self.assertIn("Auto shed event (37)", texts)
        self.assertIn("limit 150 kW", texts)
        self.assertIn("target 145 kW", texts)

    def test_day_has_both_curves_per_minute(self):
        lines = list(self.day.iter(NS + "polyline"))
        self.assertEqual([len(e.get("points").split()) for e in lines], [1440, 1440])
        self.assertIsNotNone(lines[0].get("stroke-dasharray"))   # Off dashed
        self.assertIsNone(lines[1].get("stroke-dasharray"))      # Auto solid

    def test_minutes_hold_the_same_energy_as_the_intervals(self):
        for d in self.data.values():
            per_min = sum(d["per_min"]) / 1440
            per_iv = sum(r["p_avg_kw"] for r in d["recs"]) / 96
            self.assertAlmostEqual(per_min, per_iv, delta=0.01)

    def test_intervals(self):
        self.assertEqual(self.iv.find(NS + "title").text,
                         "Quarter hours over the limit: Off 5, Auto 0")
        bars = [e for e in self.iv.iter(NS + "rect") if e.get("class") == "bar"]
        self.assertEqual(len(bars), 2 * 96)

    def test_nothing_outside_the_card(self):
        for svg in (self.day, self.iv):
            w, h = float(svg.get("width")), float(svg.get("height"))
            for e in svg.iter(NS + "polyline"):
                for pt in e.get("points").split():
                    x, y = map(float, pt.split(","))
                    self.assertTrue(0 <= x <= w and 0 <= y <= h, pt)
            for e in svg.findall(NS + "rect"):       # legend swatches sit in <g>
                x, y = float(e.get("x", 0)), float(e.get("y", 0))
                self.assertTrue(0 <= x and x + float(e.get("width")) <= w)
                self.assertTrue(0 <= y and y + float(e.get("height")) <= h)


if __name__ == "__main__":
    unittest.main()
