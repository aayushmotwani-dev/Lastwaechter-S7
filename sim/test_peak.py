import unittest

import peak
import plant
from peak import Interval, Params, Shedder, default_loads, interval_step, outputs, shed_step

T8 = 8 * 3600   # 08:00:00, start of interval 32


def loads_drawing():
    """Default loads, each drawing its nominal power."""
    loads = default_loads()
    for ld in loads:
        ld.p_act_kw = ld.p_nom_kw
    return loads


class WorkedExample(unittest.TestCase):
    """The numbers of docs/03-algorithm.md, section 4."""

    def test_three_steps(self):
        par, iv, sh = Params(), Interval(), Shedder()
        loads = loads_drawing()
        wb2, wb1, hp, comp = loads
        steps = {}
        for tod in range(T8 - 1, T8 + 482):
            base = 172.0 if tod > T8 + 450 else 140.0     # oven starts at 08:07:30
            p = base - 11.0 * wb2.shed - 11.0 * wb1.shed - 9.0 * hp.shed
            interval_step(iv, par, tod, p, tod, False, False, sh.shed_count)
            shed_step(sh, loads, par, iv.pred_kw, iv.elapsed_s, True, peak.MODE_AUTO,
                      False, iv.dt_s)
            steps[tod - T8] = (iv.energy_kwh, iv.pred_kw, sh.need_kw,
                               [ld.shed for ld in loads])
        e, pred, need, shed = steps[450]
        self.assertAlmostEqual(e, 17.5, places=6)
        self.assertAlmostEqual(pred, 140.0, places=6)
        self.assertEqual(shed, [False, False, False, False])
        e, pred, need, shed = steps[451]
        self.assertAlmostEqual(e, 17.548, places=3)
        self.assertAlmostEqual(pred, 156.0, places=6)
        self.assertAlmostEqual(need, 22.05, places=2)
        self.assertEqual(shed, [True, False, False, False])
        _, pred, need, shed = steps[461]
        self.assertAlmostEqual(pred, 150.51, places=2)
        self.assertAlmostEqual(need, 11.30, places=2)
        self.assertEqual(shed, [True, True, False, False])
        _, pred, need, shed = steps[471]
        self.assertAlmostEqual(pred, 145.15, places=2)
        self.assertAlmostEqual(need, 0.31, places=2)
        self.assertEqual(shed, [True, True, True, False])
        _, pred, need, shed = steps[481]
        self.assertAlmostEqual(pred, 140.86, places=2)
        self.assertLess(need, 0.0)
        self.assertEqual(shed, [True, True, True, False])


class Shedding(unittest.TestCase):
    def run_auto(self, loads, pred, seconds, meter_ok=True, dim=False, sh=None):
        sh = sh or Shedder()
        log = []
        for t in range(seconds):
            before = [ld.shed for ld in loads]
            shed_step(sh, loads, Params(), pred, 0, meter_ok, peak.MODE_AUTO, dim, 1)
            for ld, b in zip(loads, before):
                if ld.shed != b:
                    log.append((t, ld.name, ld.shed))
        return sh, log

    def test_order_and_step_delay(self):
        loads = loads_drawing()
        sh, log = self.run_auto(loads, 300.0, 40)
        self.assertEqual(log, [(0, "Wallbox 2", True), (10, "Wallbox 1", True),
                               (20, "Heat pump", True), (30, "Compressor", True)])
        self.assertEqual(sh.shed_count, 4)

    def test_load_without_power_is_skipped(self):
        loads = loads_drawing()
        loads[0].p_act_kw = 0.0          # no car at wallbox 2
        _, log = self.run_auto(loads, 300.0, 1)
        self.assertEqual(log, [(0, "Wallbox 1", True)])

    def test_unavailable_load_is_skipped(self):
        loads = loads_drawing()
        loads[0].available = False
        _, log = self.run_auto(loads, 300.0, 1)
        self.assertEqual(log, [(0, "Wallbox 1", True)])

    def test_no_reserve_when_all_shed(self):
        loads = loads_drawing()
        sh, _ = self.run_auto(loads, 300.0, 31)
        self.assertFalse(sh.no_reserve)              # compressor went off in step 30
        sh, _ = self.run_auto(loads, 300.0, 1, sh=sh)
        self.assertTrue(sh.no_reserve)

    def test_min_on_time(self):
        loads = loads_drawing()
        loads[0].t_state_s = 30          # wallbox 2 switched on 30 s ago, min on 120 s
        _, log = self.run_auto(loads, 300.0, 1)
        self.assertEqual(log, [(0, "Wallbox 1", True)])

    def test_min_off_time(self):
        loads = loads_drawing()
        hp = loads[2]
        hp.shed, hp.t_state_s = True, 100    # min off 300 s
        _, log = self.run_auto(loads, 50.0, 199)
        self.assertEqual(log, [])
        _, log = self.run_auto(loads, 50.0, 1)
        self.assertEqual(log, [(0, "Heat pump", False)])

    def test_hysteresis(self):
        # target 145 kW, hysteresis 10 kW, heat pump needs 9 kW of room (t_rem = 900 s)
        loads = loads_drawing()
        loads[2].shed, loads[2].t_state_s = True, 400
        _, log = self.run_auto(loads, 140.0, 1)      # below target, inside the band
        self.assertEqual(log, [])
        _, log = self.run_auto(loads, 126.5, 1)      # room 8.5 kW
        self.assertEqual(log, [])
        _, log = self.run_auto(loads, 126.0, 1)      # room 9.0 kW
        self.assertEqual(log, [(0, "Heat pump", False)])

    def test_restore_most_important_first(self):
        loads = loads_drawing()
        for ld in loads:
            ld.shed, ld.t_state_s = True, 400    # past every min off, before max off
        _, log = self.run_auto(loads, 50.0, 31)
        self.assertEqual([name for _, name, _ in log],
                         ["Compressor", "Heat pump", "Wallbox 1", "Wallbox 2"])

    def test_max_off_time(self):
        loads = loads_drawing()
        for ld in loads:
            ld.p_act_kw = 0.0
        hp = loads[2]
        hp.shed, hp.t_state_s, hp.p_act_kw = True, 1799, 9.0
        sh, log = self.run_auto(loads, 300.0, 1)
        self.assertEqual(log, [(0, "Heat pump", False)])
        self.assertTrue(sh.no_reserve)               # back on, min on time blocks it

    def test_force_on(self):
        loads = loads_drawing()
        comp = loads[3]
        comp.shed, comp.t_state_s, comp.force_on = True, 5, True
        for ld in loads[:3]:
            ld.shed, ld.t_state_s = True, 0
        sh, log = self.run_auto(loads, 300.0, 1)
        self.assertEqual(log, [(0, "Compressor", False)])
        sh, log = self.run_auto(loads, 300.0, 400, sh=sh)
        self.assertEqual(log, [])

    def test_blind_mode_sheds_everything(self):
        loads = loads_drawing()
        for ld in loads:
            ld.p_act_kw = 0.0                         # power unknown or zero
        sh, log = self.run_auto(loads, 0.0, 31, meter_ok=False)
        self.assertEqual(len(log), 4)
        self.assertEqual(sh.need_kw, peak.NEED_BLIND_KW)


class Dimming14a(unittest.TestCase):
    def test_outputs(self):
        loads, par = default_loads(), Params()
        self.assertEqual(outputs(loads, par, False)["wb1_a"], 16)
        self.assertEqual(outputs(loads, par, True)["wb1_a"], 6)
        loads[1].shed = True
        self.assertEqual(outputs(loads, par, True)["wb1_a"], 0)
        self.assertEqual(outputs(loads, par, True)["wb2_a"], 6)
        self.assertLessEqual(3 * 230 * par.wb_dim_a / 1000, par.dim_kw)

    def test_sg_ready_and_compressor(self):
        loads, par = default_loads(), Params()
        out = outputs(loads, par, False)
        self.assertEqual((out["sg1"], out["sg2"], out["comp_block"]), (False, False, False))
        loads[2].shed = loads[3].shed = True
        out = outputs(loads, par, False)
        self.assertEqual((out["sg1"], out["sg2"], out["comp_block"]), (True, False, True))

    def test_restore_counts_dimmed_power(self):
        # room 5 kW: a wallbox (11 kW) only fits while it is dimmed to 4.2 kW
        for dim, expect in ((False, True), (True, False)):
            loads = loads_drawing()
            loads[1].shed = True
            shed_step(Shedder(), loads, Params(), 130.0, 0, True, peak.MODE_AUTO, dim, 1)
            self.assertEqual(loads[1].shed, expect)


class DimmingEnds(unittest.TestCase):
    def step(self, sh, loads, pred, dim, mode=peak.MODE_AUTO):
        shed_step(sh, loads, Params(), pred, 0, True, mode, dim, 1)
        out = outputs(loads, Params(), dim)
        return out["wb1_a"], out["wb2_a"]

    def test_release_one_at_a_time(self):
        loads, sh = loads_drawing(), Shedder()
        self.assertEqual(self.step(sh, loads, 50.0, True), (6, 6))
        currents = [self.step(sh, loads, 50.0, False) for _ in range(11)]
        self.assertEqual(currents[0], (16, 6))      # wallbox 1 first (reverse order)
        self.assertEqual(currents[9], (16, 6))      # 10 s step delay
        self.assertEqual(currents[10], (16, 16))

    def test_stays_dimmed_without_room(self):
        # room 5 kW, going from 4.2 kW to 11 kW needs 6.8 kW
        loads, sh = loads_drawing(), Shedder()
        self.step(sh, loads, 130.0, True)
        for _ in range(30):
            currents = self.step(sh, loads, 130.0, False)
        self.assertEqual(currents, (6, 6))

    def test_shed_and_limited_comes_back_dimmed(self):
        # shed during dimming: it comes back at 4.2 kW first, so 5 kW of room is enough
        loads, sh = loads_drawing(), Shedder()
        loads[1].shed = loads[1].limited = True
        self.assertEqual(self.step(sh, loads, 130.0, False), (6, 16))

    def test_off_mode_releases_at_once(self):
        loads, sh = loads_drawing(), Shedder()
        self.step(sh, loads, 50.0, True, peak.MODE_OFF)
        self.assertEqual(self.step(sh, loads, 50.0, False, peak.MODE_OFF), (16, 16))


class MeterCheck(unittest.TestCase):
    def feed(self, values, par=None):
        iv, par = Interval(), par or Params()
        for t, (p, e, comm) in enumerate(values):
            interval_step(iv, par, T8 + t, p, e, comm, False, 0)
        return iv

    def test_ok(self):
        iv = self.feed([(100.0, 1000 + 28 * t, False) for t in range(20)])
        self.assertEqual(iv.fault, peak.F_NONE)

    def test_comm_loss_holds_last_value(self):
        iv = self.feed([(100.0, 1000 + 28 * t, False) for t in range(5)] + [(0.0, 0, True)])
        self.assertEqual(iv.fault, peak.F_METER_COMM)
        self.assertAlmostEqual(iv.pred_kw, 100.0, places=6)

    def test_out_of_range(self):
        self.assertEqual(self.feed([(400.1, 1, False)]).fault, peak.F_METER_RANGE)
        self.assertEqual(self.feed([(-5.1, 1, False)]).fault, peak.F_METER_RANGE)
        self.assertEqual(self.feed([(400.0, 1, False)]).fault, peak.F_NONE)

    def test_frozen_counter(self):
        iv = self.feed([(100.0, 5000, False)] * 11)
        self.assertEqual(iv.fault, peak.F_METER_FROZEN)
        iv = self.feed([(100.0, 5000, False)] * 10)
        self.assertEqual(iv.fault, peak.F_NONE)
        iv = self.feed([(0.5, 5000, False)] * 30)     # almost no load: counter may stand
        self.assertEqual(iv.fault, peak.F_NONE)


class Modes(unittest.TestCase):
    def test_off_restores_after_min_off(self):
        loads = loads_drawing()
        hp = loads[2]
        hp.shed, hp.t_state_s = True, 290
        sh = Shedder()
        for _ in range(9):
            shed_step(sh, loads, Params(), 300.0, 0, True, peak.MODE_OFF, False, 1)
        self.assertTrue(hp.shed)
        shed_step(sh, loads, Params(), 300.0, 0, True, peak.MODE_OFF, False, 1)
        self.assertFalse(hp.shed)

    def test_manual(self):
        loads = loads_drawing()
        loads[2].manual_shed = True
        sh = Shedder()
        shed_step(sh, loads, Params(), 0.0, 0, True, peak.MODE_MANUAL, False, 1)
        self.assertEqual([ld.shed for ld in loads], [False, False, True, False])
        loads[2].manual_shed = False
        shed_step(sh, loads, Params(), 0.0, 0, True, peak.MODE_MANUAL, False, 1)
        self.assertTrue(loads[2].shed)                # min off time 300 s


class IntervalRecord(unittest.TestCase):
    def test_records(self):
        iv, par = Interval(), Params()
        recs = []
        for t in range(T8 + 600, T8 + 1801):       # start in the middle of an interval
            rec = interval_step(iv, par, t, 120.0, t, False, t >= T8 + 1700, t // 100)
            if rec:
                recs.append(rec)
        first, second = recs
        self.assertFalse(first["valid"])
        self.assertTrue(second["valid"])
        self.assertEqual(second["index"], 33)
        self.assertAlmostEqual(second["energy_kwh"], 30.0, places=6)
        self.assertAlmostEqual(second["p_avg_kw"], 120.0, places=6)
        self.assertEqual(second["shed_events"], 306 - 297)
        self.assertEqual(second["dim_s"], 101)

    def test_clock_stepped_back(self):
        iv, par = Interval(), Params()
        interval_step(iv, par, T8 + 898, 100.0, 1, False, False, 0)
        interval_step(iv, par, T8 + 899, 100.0, 2, False, False, 0)
        self.assertIsNotNone(interval_step(iv, par, T8 + 900, 100.0, 3, False, False, 0))
        e = iv.energy_kwh
        # NTP steps the clock back by 1 s across the quarter-hour boundary
        self.assertIsNone(interval_step(iv, par, T8 + 899, 100.0, 4, False, False, 0))
        self.assertEqual(iv.dt_s, 0)
        self.assertEqual(iv.energy_kwh, e)
        self.assertIsNone(interval_step(iv, par, T8 + 900, 100.0, 5, False, False, 0))
        self.assertEqual(iv.index, 33)

    def test_midnight(self):
        iv, par = Interval(), Params()
        interval_step(iv, par, 86399, 50.0, 0, False, False, 0)
        rec = interval_step(iv, par, 0, 50.0, 14, False, False, 0)
        self.assertEqual(iv.dt_s, 1)
        self.assertEqual(rec["index"], 95)
        self.assertEqual(iv.index, 0)


class Day(unittest.TestCase):
    def test_manager_keeps_the_limit(self):
        par = Params()
        off = max(r["p_avg_kw"] for r in plant.run_day(peak.MODE_OFF, par))
        auto = plant.run_day(peak.MODE_AUTO, par)
        self.assertGreater(off, par.limit_kw)
        self.assertLessEqual(max(r["p_avg_kw"] for r in auto), par.limit_kw)
        self.assertEqual(len(auto), 96)


if __name__ == "__main__":
    unittest.main()
