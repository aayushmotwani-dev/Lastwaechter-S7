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

    def test_low_pressure_releases_the_compressor_without_the_second_tick(self):
        # with a failed clock read shed_step() does not run, so the output
        # itself has to follow the pressure switch
        loads = default_loads()
        loads[3].shed = loads[3].force_on = True
        self.assertFalse(outputs(loads, Params(), False)["comp_block"])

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
        self.assertEqual(second["dim_s"], 100)         # seconds 1700-1800

    def test_clock_stepped_back(self):
        iv, par = Interval(), Params()
        interval_step(iv, par, T8 + 898, 100.0, 1, False, False, 0)
        interval_step(iv, par, T8 + 899, 100.0, 2, False, False, 0)
        self.assertIsNotNone(interval_step(iv, par, T8 + 900, 100.0, 3, False, False, 0))
        e = iv.energy_kwh
        # NTP steps the clock back by 1 s across the quarter-hour boundary:
        # real time still passes, the interval stays the same and valid
        self.assertIsNone(interval_step(iv, par, T8 + 899, 100.0, 4, False, False, 0))
        self.assertIsNone(interval_step(iv, par, T8 + 900, 100.0, 5, False, False, 0))
        self.assertEqual(iv.index, 33)
        self.assertAlmostEqual(iv.energy_kwh, e + 2 * 100.0 / 3600)
        self.assertTrue(iv.valid)

    def test_midnight(self):
        iv, par = Interval(), Params()
        interval_step(iv, par, 86399, 50.0, 0, False, False, 0)
        rec = interval_step(iv, par, 0, 50.0, 14, False, False, 0)
        self.assertEqual(iv.dt_s, 1)
        self.assertEqual(rec["index"], 95)
        self.assertEqual(iv.index, 0)
        self.assertTrue(iv.valid)
        # set back by 1 s over midnight: wait, do not reopen 23:45-24:00
        self.assertIsNone(interval_step(iv, par, 86399, 50.0, 28, False, False, 0))
        self.assertIsNone(interval_step(iv, par, 0, 50.0, 42, False, False, 0))
        self.assertEqual(iv.index, 0)

    def test_start_in_the_first_quarter_hour(self):
        iv, recs = Interval(), []
        for tod in range(420, 1801):              # 00:07 to 00:30
            rec = interval_step(iv, Params(), tod, 50.0, tod, False, False, 0)
            if rec:
                recs.append(rec)
        self.assertEqual([(r["index"], r["valid"]) for r in recs], [(0, False), (1, True)])


class EdgeCases(unittest.TestCase):
    def shed_once(self, loads, pred, mode=peak.MODE_AUTO, dim=False, meter_ok=True):
        sh = Shedder()
        before = [ld.shed for ld in loads]
        shed_step(sh, loads, Params(), pred, 0, meter_ok, mode, dim, 1)
        return sh, [ld.name for ld, b in zip(loads, before) if ld.shed != b]

    # target 145 kW, t_rem 900 s, so need = pred - 145; need up to 0.1 kW is rounding
    def test_prediction_at_target(self):
        for pred, expect in ((144.99, []), (145.0, []), (145.01, []), (145.09, []),
                             (145.11, ["Wallbox 2"]), (150.0, ["Wallbox 2"])):
            self.assertEqual(self.shed_once(loads_drawing(), pred)[1], expect, pred)

    def test_constant_power_at_target_sheds_nothing(self):
        # rounding in the energy sum must not create a need at exactly 145 kW
        iv, sh, loads = Interval(), Shedder(), loads_drawing()
        for tod in range(T8 - 1, T8 + 900):
            peak.cycle(iv, sh, loads, Params(), tod, 145.0, tod, False, peak.MODE_AUTO, False)
        self.assertEqual(sh.shed_count, 0)

    def test_hysteresis_edge(self):
        # heat pump needs 9 kW of room: pred 126.0 gives exactly 9.0
        for pred, back in ((126.01, False), (126.0, True), (125.99, True)):
            loads = loads_drawing()
            loads[2].shed, loads[2].t_state_s = True, 400
            self.assertEqual(self.shed_once(loads, pred)[1] == ["Heat pump"], back, pred)

    def test_min_times_at_the_boundary(self):
        # t_state grows by 1 s inside the step before it is compared
        for t_state, expect in ((118, []), (119, ["Wallbox 2"])):
            loads = loads_drawing()
            loads[0].t_state_s = t_state                      # min on 120 s
            for ld in loads[1:]:
                ld.available = False
            self.assertEqual(self.shed_once(loads, 300.0)[1], expect)
        for t_state, expect in ((298, []), (299, ["Heat pump"])):
            loads = loads_drawing()
            loads[2].shed, loads[2].t_state_s = True, t_state  # min off 300 s
            self.assertEqual(self.shed_once(loads, 50.0)[1], expect)

    def test_all_shed_and_still_over(self):
        loads = loads_drawing()
        for ld in loads:
            ld.shed, ld.t_state_s = True, 50
        sh, changed = self.shed_once(loads, 300.0)
        self.assertEqual(changed, [])
        self.assertTrue(sh.no_reserve)

    def test_equal_priority_follows_the_table(self):
        loads = loads_drawing()
        loads[1].p_nom_kw = loads[0].p_nom_kw
        self.assertEqual(self.shed_once(loads, 300.0)[1], ["Wallbox 2"])
        for ld in loads[:2]:
            ld.shed, ld.t_state_s = True, 400
        self.assertEqual(self.shed_once(loads, 50.0)[1], ["Wallbox 1"])

    def test_max_off_one_load_per_step(self):
        loads = loads_drawing()
        for ld in loads[2:]:
            ld.shed, ld.t_state_s = True, ld.max_off_s
        sh, log = Shedder(), []
        for t in range(11):
            before = [ld.shed for ld in loads]
            shed_step(sh, loads, Params(), 300.0, 0, True, peak.MODE_AUTO, False, 1)
            log += [(t, ld.name) for ld, b in zip(loads, before) if ld.shed != b]
        self.assertEqual(log, [(0, "Compressor"), (10, "Heat pump")])

    def test_max_off_never_cuts_min_off(self):
        loads = loads_drawing()
        hp = loads[2]
        hp.max_off_s, hp.shed, hp.t_state_s = 100, True, 150     # min off 300 s
        self.assertEqual(self.shed_once(loads, 50.0)[1], [])

    def test_sg_ready_held_during_min_on(self):
        loads = loads_drawing()
        hp = loads[2]
        hp.t_state_s = 0                  # heat pump just came back
        for ld in loads[:2] + loads[3:]:
            ld.available = False
        sh = Shedder()
        sg = []
        for _ in range(601):
            shed_step(sh, loads, Params(), 300.0, 0, True, peak.MODE_AUTO, False, 1)
            sg.append(outputs(loads, Params(), False)["sg1"])
        self.assertEqual(sg.index(True), 599)                     # min on 600 s

    def test_dimming_while_wallbox_in_fault(self):
        loads, sh = loads_drawing(), Shedder()
        loads[1].available = False
        shed_step(sh, loads, Params(), 50.0, 0, True, peak.MODE_AUTO, True, 1)
        self.assertEqual(outputs(loads, Params(), True)["wb1_a"], 6)
        for _ in range(30):
            shed_step(sh, loads, Params(), 50.0, 0, True, peak.MODE_AUTO, False, 1)
        self.assertEqual(outputs(loads, Params(), False)["wb1_a"], 6)   # held while silent
        loads[1].available = True
        for _ in range(10):
            shed_step(sh, loads, Params(), 50.0, 0, True, peak.MODE_AUTO, False, 1)
        self.assertEqual(outputs(loads, Params(), False)["wb1_a"], 16)

    def test_dimming_on_the_quarter_hour(self):
        iv, recs = Interval(), []
        for tod in range(T8 + 899, T8 + 2701):
            rec = interval_step(iv, Params(), tod, 100.0, tod, False,
                                T8 + 900 <= tod < T8 + 1800, 0)
            if rec:
                recs.append(rec)
        self.assertEqual([r["dim_s"] for r in recs], [0, 900, 0])


class MeterEdges(unittest.TestCase):
    def step_all(self, values, par=None):
        iv, par = Interval(), par or Params()
        for t, (p, e) in enumerate(values):
            interval_step(iv, par, T8 + t, p, e, False, False, 0)
        return iv

    def test_pv_export(self):
        iv = self.step_all([(-3.0, 1000)] * 5)
        self.assertEqual(iv.fault, peak.F_NONE)
        self.assertLess(iv.pred_kw, 0.0)
        self.assertEqual(self.step_all([(-50.0, 1000)]).fault, peak.F_METER_RANGE)
        self.assertEqual(self.step_all([(-50.0, 1000)], Params(p_min_kw=-100.0)).fault,
                         peak.F_NONE)

    def test_zero_power(self):
        iv = self.step_all([(0.0, 1000)] * 30)
        self.assertEqual((iv.fault, iv.pred_kw), (peak.F_NONE, 0.0))

    def test_impossible_values_hold_the_last_good_one(self):
        for bad in (float("nan"), float("inf"), -float("inf"), 1e12, 2147483.647):
            iv = self.step_all([(100.0, 1000 + 28 * t) for t in range(3)] + [(bad, 1100)])
            self.assertEqual(iv.fault, peak.F_METER_RANGE, bad)
            self.assertAlmostEqual(iv.pred_kw, 100.0, places=6)

    def test_counter_wrap_and_reset(self):
        for after in (0, 5):          # 32-bit wrap, or a meter replaced and reset
            iv = self.step_all([(100.0, 2**32 - 60 + 28 * t) for t in range(2)]
                               + [(100.0, after + 28 * t) for t in range(20)])
            self.assertEqual(iv.fault, peak.F_NONE)
            self.assertAlmostEqual(iv.energy_kwh, 21 * 100.0 / 3600)


class ClockEdges(unittest.TestCase):
    def run_clock(self, tods, p=100.0):
        iv, recs = Interval(), []
        for tod in tods:
            rec = interval_step(iv, Params(), tod, p, tod, False, False, 0)
            if rec:
                recs.append(rec)
        return iv, recs

    def test_start_in_the_middle_predicts_the_present_power(self):
        iv, _ = self.run_clock(range(T8 + 450, T8 + 452), 172.0)
        self.assertAlmostEqual(iv.pred_kw, 172.0, places=6)

    def test_small_steps_do_not_change_the_average(self):
        # 149 kW all the time: no clock correction may turn that into a valid
        # record above 150 kW, or F07 would be a false alarm
        for step in (-9, -5, -1, 5, 10):
            with self.subTest(step=step):
                tods = list(range(T8 - 5, T8 + 500)) + list(range(T8 + 499 + step, T8 + 905))
                iv, recs = self.run_clock(tods, 149.0)
                self.assertEqual((recs[-1]["index"], recs[-1]["valid"]), (32, True))
                self.assertAlmostEqual(recs[-1]["p_avg_kw"], 149.0, places=6)
                self.assertAlmostEqual(iv.pred_kw, 149.0, places=6)

    def test_prediction_after_a_small_step(self):
        # set back by 9 s, 11 s before the end of the quarter hour
        tods = list(range(T8 - 5, T8 + 890)) + list(range(T8 + 880, T8 + 899))
        iv, _ = self.run_clock(tods, 149.0)
        self.assertAlmostEqual(iv.pred_kw, 149.0, places=6)

    def test_jump_inside_the_quarter_hour(self):
        for start in (T8 + 700, T8 + 100):      # forward and back by 300 s
            with self.subTest(start=start):
                tods = list(range(T8 - 5, T8 + 401)) + list(range(start, start + 10))
                iv, _ = self.run_clock(tods, 172.0)
                self.assertAlmostEqual(iv.pred_kw, 172.0, places=6)
                self.assertFalse(iv.valid)

    def test_jump_forward_one_hour(self):
        tods = list(range(T8 + 890, T8 + 905)) + list(range(T8 + 3600 + 905, T8 + 3600 + 2710))
        iv, recs = self.run_clock(tods)
        self.assertEqual([(r["index"], r["valid"]) for r in recs],
                         [(32, False), (33, False), (37, False), (38, True)])
        self.assertAlmostEqual(recs[-1]["p_avg_kw"], 100.0, places=6)

    def test_jump_back_one_hour(self):
        tods = list(range(T8 + 890, T8 + 1000)) + list(range(T8 - 3600 + 1000, T8 - 3600 + 2710))
        iv, recs = self.run_clock(tods)
        self.assertEqual([(r["index"], r["valid"]) for r in recs],
                         [(32, False), (33, False), (29, False), (30, True)])
        self.assertTrue(all(r["energy_kwh"] >= 0 for r in recs))

    def test_back_five_seconds_over_the_boundary(self):
        tods = list(range(T8 + 890, T8 + 903)) + list(range(T8 + 898, T8 + 1810))
        iv, recs = self.run_clock(tods)
        self.assertEqual([r["index"] for r in recs], [32, 33])     # 33 once, not twice
        self.assertTrue(recs[1]["valid"])
        self.assertAlmostEqual(recs[1]["energy_kwh"], 905 * 100.0 / 3600)   # 900 s + 5 s set back


class Day(unittest.TestCase):
    def test_manager_keeps_the_limit(self):
        par = Params()
        off = max(r["p_avg_kw"] for r in plant.run_day(peak.MODE_OFF, par))
        auto = plant.run_day(peak.MODE_AUTO, par)
        self.assertGreater(off, par.limit_kw)
        self.assertLessEqual(max(r["p_avg_kw"] for r in auto), par.limit_kw)
        self.assertEqual(len(auto), 96)

    def test_interval_index_as_clock_time(self):
        self.assertEqual([plant.hhmm(i) for i in (0, 33, 95)], ["00:00", "08:15", "23:45"])


class Alarms(unittest.TestCase):
    """Alarm region of OB1: each code from its own cause, and which codes are faults."""
    QUIET = dict(meter_fault=peak.F_NONE, sub_fault=False, wb1_fault=False, wb2_fault=False,
                 closed_over=False, f07_before=False, ack=False, no_reserve=False,
                 comp_forced_on=False, clock_ok=True, year=2026, dim14a=False)

    def on(self, **cause):
        a = peak.alarms(**{**self.QUIET, **cause})
        return {k for k, v in a.items() if v}

    def test_quiet(self):
        self.assertEqual(self.on(), set())

    def test_each_code(self):
        cases = ((dict(meter_fault=peak.F_METER_COMM), "F01", True),
                 (dict(meter_fault=peak.F_METER_RANGE), "F02", True),
                 (dict(meter_fault=peak.F_METER_FROZEN), "F03", True),
                 (dict(sub_fault=True), "F04", True),
                 (dict(wb1_fault=True), "F05", True),
                 (dict(wb2_fault=True), "F06", True),
                 (dict(closed_over=True), "F07", True),
                 (dict(no_reserve=True), "F08", False),       # warning
                 (dict(comp_forced_on=True), "F09", False),   # info
                 (dict(year=2024), "F10", True),
                 (dict(dim14a=True), "M01", False))           # message
        for cause, code, fault in cases:
            with self.subTest(code=code):
                self.assertEqual(self.on(**cause), {code} | ({"any_fault"} if fault else set()))

    def test_f07_latched_until_ack(self):
        self.assertIn("F07", self.on(f07_before=True))
        self.assertNotIn("F07", self.on(f07_before=True, ack=True))
        self.assertIn("F07", self.on(closed_over=True, f07_before=True, ack=True))

    def test_f10_clock_not_set(self):
        self.assertIn("F10", self.on(clock_ok=False))          # RD_SYS_T failed
        self.assertIn("F10", self.on(year=2024))
        self.assertNotIn("F10", self.on(year=2025))


if __name__ == "__main__":
    unittest.main()
