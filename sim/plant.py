"""Factory model for Lastwaechter S7, one step per second.

The numbers are example values for a small factory, not measured data.
Run this file to simulate one day with and without the peak-load manager.
"""
import random

import peak

# Base load that cannot be shed (machines, lighting, IT), kW at the hour.
# Linear in between. Day shift from 06:00, morning heat-up 07:00-09:00.
BASE_PROFILE = [
    (0.0, 35), (6.0, 35), (6.5, 95), (7.0, 120), (9.0, 120), (9.5, 95),
    (12.0, 95), (12.25, 70), (12.75, 70), (13.0, 95), (22.0, 90), (22.5, 35),
    (24.0, 35),
]
PHASE_KW_PER_A = 3 * 230 / 1000   # 3 phases at 230 V
WB_FAILSAFE_A = 6                 # wallbox current when the PLC stops writing
WB_FAILSAFE_S = 30
COMP_KW, HP_KW = 22.0, 9.0


def base_kw(tod_s):
    h = tod_s / 3600
    for (h0, p0), (h1, p1) in zip(BASE_PROFILE, BASE_PROFILE[1:]):
        if h0 <= h <= h1:
            return p0 + (p1 - p0) * (h - h0) / (h1 - h0)
    return BASE_PROFILE[-1][1]


class Car:
    def __init__(self, arrive_s, leave_s, need_kwh):
        self.arrive_s, self.leave_s, self.need_kwh = arrive_s, leave_s, need_kwh


class Plant:
    def __init__(self, tod_s=0, seed=1):
        self.rng = random.Random(seed)
        self.tod_s = tod_s
        self.energy_wh = 12_345_678.0   # meter reading at start, arbitrary
        self.pressure_bar = 7.5
        self.comp_on = False
        self.cars = [Car(7 * 3600 + 1800, 17 * 3600, 30.0),   # wallbox 1
                     Car(8 * 3600, 16 * 3600, 25.0)]          # wallbox 2
        # Signals from the PLC, as wired or written over Modbus
        self.comp_block = False
        self.sg1 = self.sg2 = False
        self.dim14a = False
        self.wb_set_a = [16, 16]
        self.wb_write_s = [tod_s, tod_s]
        # Measured values
        self.p_base_kw = self.p_comp_kw = self.p_hp_kw = self.p_grid_kw = 0.0
        self.p_wb_kw = [0.0, 0.0]
        self.wb_applied_a = [0, 0]
        self.wb_status = [0, 0]

    def write_wallbox(self, i, amps):
        self.wb_set_a[i] = amps
        self.wb_write_s[i] = self.tod_s

    @property
    def pressure_ok(self):
        return self.pressure_bar >= 6.0

    def step(self):
        self.tod_s = (self.tod_s + 1) % 86400
        h = self.tod_s / 3600
        working = 6 <= h < 22
        self.p_base_kw = base_kw(self.tod_s) + self.rng.gauss(0, 3)

        # Compressor: two-point pressure control, held off by DQ_CompBlock
        if self.comp_block or self.pressure_bar > 8.0:
            self.comp_on = False
        elif self.pressure_bar < 7.0:
            self.comp_on = True
        self.pressure_bar += (0.012 if self.comp_on else 0.0) - (0.004 if working else 0.0005)
        self.p_comp_kw = COMP_KW if self.comp_on else 0.0

        # Heat pump: heat demand 20 of every 30 min. SG Ready 1:0 blocks it,
        # the §14a input limits it to 4.2 kW.
        blocked = self.sg1 and not self.sg2
        demand = self.tod_s % 1800 < 1200
        if blocked or not demand:
            self.p_hp_kw = 0.0
        else:
            self.p_hp_kw = min(HP_KW, 4.2) if self.dim14a else HP_KW

        # Wallboxes: fall back to the failsafe current when no setpoint arrives
        for i, car in enumerate(self.cars):
            if (self.tod_s - self.wb_write_s[i]) % 86400 > WB_FAILSAFE_S:
                amps = WB_FAILSAFE_A
            else:
                amps = self.wb_set_a[i]
            self.wb_applied_a[i] = amps
            present = car.arrive_s <= self.tod_s < car.leave_s
            charging = present and car.need_kwh > 0 and amps >= 6
            self.p_wb_kw[i] = PHASE_KW_PER_A * min(amps, 16) if charging else 0.0
            car.need_kwh -= self.p_wb_kw[i] / 3600
            self.wb_status[i] = 0 if not present else (2 if charging else 1)

        self.p_grid_kw = self.p_base_kw + self.p_comp_kw + self.p_hp_kw + sum(self.p_wb_kw)
        self.energy_wh += self.p_grid_kw * 1000 / 3600


def run_day(mode, par=None, dim_from_s=10 * 3600, dim_to_s=10 * 3600 + 1800, seed=1,
            seconds=None):
    """Simulate one day with the reference logic. Returns the 96 interval records.

    If seconds is a list, one dict per second is appended to it for the chart
    and the replay: plant values, the interval state and each load's flags.
    The flags and setpoints are the PLC's after this second's cycle; the plant
    applies them in the next second.
    """
    par = par or peak.Params()
    start = 86400 - 60                       # 23:59:00 the day before
    plant = Plant(tod_s=start, seed=seed)
    loads = peak.default_loads()
    iv, sh = peak.Interval(), peak.Shedder()
    records = []
    for _ in range(60 + 86400):
        plant.step()
        dim = dim_from_s <= plant.tod_s < dim_to_s
        wb2, wb1, hp, comp = loads
        wb1.p_act_kw, wb2.p_act_kw = plant.p_wb_kw
        hp.p_act_kw, comp.p_act_kw = plant.p_hp_kw, plant.p_comp_kw
        comp.force_on = not plant.pressure_ok
        rec, out = peak.cycle(iv, sh, loads, par, plant.tod_s, plant.p_grid_kw,
                              int(plant.energy_wh), False, mode, dim)
        if rec is not None and rec["valid"]:
            records.append(rec)
        plant.write_wallbox(0, out["wb1_a"])
        plant.write_wallbox(1, out["wb2_a"])
        plant.sg1, plant.sg2 = out["sg1"], out["sg2"]
        plant.comp_block = out["comp_block"]
        plant.dim14a = dim
        if seconds is not None:
            seconds.append({
                "t": plant.tod_s, "p_kw": plant.p_grid_kw, "shed_count": sh.shed_count,
                "e_kwh": iv.energy_kwh, "elapsed_s": iv.elapsed_s, "pred_kw": iv.pred_kw,
                "dim": dim, "wb_a": (out["wb1_a"], out["wb2_a"]),
                "wb_status": tuple(plant.wb_status), "pressure_bar": plant.pressure_bar,
                "loads": {ld.name: (ld.shed, ld.limited, ld.force_on, ld.p_act_kw)
                          for ld in loads}})
    return records


def hhmm(index):
    return f"{index * 15 // 60:02d}:{index * 15 % 60:02d}"


def main():
    par = peak.Params()
    print(f"Peak limit {par.limit_kw:.0f} kW, target {par.limit_kw - par.margin_kw:.0f} kW, "
          f"14a EnWG dimming 10:00-10:30\n")
    print("Mode   Highest 15-min average   Intervals over limit   Shed events")
    for name, mode in (("Off", peak.MODE_OFF), ("Auto", peak.MODE_AUTO)):
        recs = run_day(mode, par)
        top = max(recs, key=lambda r: r["p_avg_kw"])
        over = sum(r["p_avg_kw"] > par.limit_kw for r in recs)
        sheds = sum(r["shed_events"] for r in recs)
        print(f"{name:<6} {top['p_avg_kw']:6.1f} kW at {hhmm(top['index'])}"
              f"{over:17d}{sheds:20d}")


if __name__ == "__main__":
    main()
