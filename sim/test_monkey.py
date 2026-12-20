"""Monkey and property tests for peak.py, plant.py and modbus_sim.py.

Random days with meter dropouts, wallbox faults, clock steps and §14a signals
are run second by second, and a list of invariants from the spec is checked
after every second. The Modbus simulator gets random and malformed frames.

    python test_monkey.py                 # long run: 5 seeds x 50,000 s, 5 seeds x 10,000 frames
    python -m unittest test_monkey        # short run, part of the normal test suite
"""
import math
import random
import socket
import struct
import sys
import threading
import time
import unittest
from unittest import mock

import modbus_sim as mb
import peak
import plant as plantmod

SEEDS = [11, 23, 37, 41, 59]
AGE_S = 5           # LW_Modbus: no good read for 5 s -> fault
U32 = 1 << 32


# ---------------------------------------------------------------- scenarios

def _episodes(rng, n, mean_gap, dur_lo, dur_hi):
    t = rng.expovariate(1 / mean_gap)
    while t < n:
        d = rng.randint(dur_lo, dur_hi)
        yield int(t), min(n, int(t) + d)
        t += d + rng.expovariate(1 / mean_gap)


def make_scenario(seed, n):
    """Everything random about one run, so that Off and Auto see the same day."""
    rng = random.Random(seed)
    sc = {"seed": seed, "n": n, "start": rng.randrange(86400)}

    par = peak.Params(limit_kw=rng.choice([110.0, 130.0, 150.0, 170.0]),
                      hyst_kw=rng.choice([0.0, 5.0, 10.0, 20.0]),
                      step_delay_s=rng.choice([1, 5, 10, 30]))
    loads = peak.default_loads()
    for ld in loads:
        ld.min_on_s = rng.choice([0, 60, ld.min_on_s, 900])
        ld.min_off_s = rng.choice([0, 30, ld.min_off_s, 600])
        ld.max_off_s = rng.choice([0, 120, ld.max_off_s, 2400])
    if rng.random() < 0.3:                    # two loads with equal priority data
        loads[0].p_nom_kw = loads[1].p_nom_kw = 11.0
    sc["par"], sc["loads"] = par, loads

    # base load: random steps on top of the plant profile, sometimes PV export
    extra = [0.0] * n
    level = 0.0
    for a, b in _episodes(rng, n, 1500, 60, 3000):
        level = rng.choice([-150.0, -60.0, -20.0, 0.0, 15.0, 40.0, 80.0])
        for t in range(a, b):
            extra[t] = level
    sc["extra"] = extra

    def channel(kinds, mean_gap, lo, hi):
        arr = ["ok"] * n
        for a, b in _episodes(rng, n, mean_gap, lo, hi):
            k = rng.choice(kinds)
            for t in range(a, b):
                arr[t] = k
        return arr

    sc["meter"] = channel(["off", "frozen", "bad", "nan", "inf", "huge"], 4000, 2, 400)
    sc["sub"] = channel(["off"], 6000, 2, 300)
    sc["wb1"] = channel(["off", "stuck"], 5000, 2, 400)
    sc["wb2"] = channel(["off", "stuck"], 5000, 2, 400)

    dim = [False] * n
    for a, b in _episodes(rng, n, 5000, 30, 3600):
        if rng.random() < 0.5:                  # start and end on a quarter hour
            a += (-(sc["start"] + a)) % 900
            b = a + 900 * rng.randint(1, 3)
        for t in range(a, min(b, n)):
            dim[t] = True
    sc["dim"] = dim

    # clock steps of the PLC clock against real time, and meter counter resets
    sc["clock"] = {rng.randrange(1, n): step
                   for step in (1, -1, 5, -5, 3600, -3600, 43200, -43200, 45000)}
    sc["counter"] = {int(rng.uniform(0, n)): rng.choice(["reset", "wrap"])
                     for _ in range(rng.randint(1, 3))}

    modes = [peak.MODE_AUTO] * n
    manual = [[False] * 4 for _ in range(n)]
    for a, b in _episodes(rng, n, 3000, 60, 1500):
        m = rng.choice([peak.MODE_OFF, peak.MODE_MANUAL])
        flags = [rng.random() < 0.5 for _ in range(4)]
        for t in range(a, b):
            modes[t] = m
            manual[t] = flags
    sc["modes"], sc["manual"] = modes, manual

    sc["cars"] = [(rng.randrange(86400), rng.randint(3600, 30000), rng.uniform(5, 60))
                  for _ in range(2)]
    return sc


# ---------------------------------------------------------------- one run

class Violation(AssertionError):
    pass


def run(sc, mode_kind, check=True):
    """mode_kind: "off", "auto" or "mixed". Returns the valid records."""
    n, par = sc["n"], sc["par"]
    loads = [peak.Load(**vars(ld)) for ld in sc["loads"]]
    wb2, wb1, hp, comp = loads
    iv, sh = peak.Interval(), peak.Shedder()
    pl = plantmod.Plant(tod_s=sc["start"], seed=sc["seed"])
    pl.cars = [plantmod.Car(a, a + d, need) for a, d, need in sc["cars"]]
    extra = [0.0]
    orig_base = plantmod.base_kw

    offset = 0                         # PLC clock minus real clock
    e_offset = 0                       # meter counter reset or wrap
    meter_held = (0.0, 0)
    meter_age = 0
    wb_age = [0, 0]                    # seconds without a good read (offline)
    wb_diff = [0, 0]                   # seconds with setpoint not taken over (stuck)
    wb_held = [0.0, 0.0]
    sub_age, sub_held = 0, (0.0, 0.0)
    wb_set = [16, 16]

    last_switch = [None] * 4           # real second of the last switch per load
    last_action = None                 # real second of the last Auto action
    seen = set()
    true_e = 0.0                       # real energy of the running interval
    iv_fault = False                   # meter fault or clock step seen in it
    records = []
    no_reserve = False                 # F08 seen in the running interval
    dim_prev = False
    prev_wb_set = [16, 16]

    def fail(t, msg):
        raise Violation(f"seed {sc['seed']} {mode_kind} t={t}: {msg}")

    with mock.patch.object(plantmod, "base_kw", lambda tod: max(0.0, orig_base(tod) + extra[0])):
        for t in range(n):
            extra[0] = sc["extra"][t]
            pl.step()
            jumped = False
            if t in sc["clock"]:
                offset += sc["clock"][t]
                jumped = abs(sc["clock"][t]) > 10
            if t in sc["counter"]:
                e_offset = (-int(pl.energy_wh) if sc["counter"][t] == "reset"
                            else U32 - int(pl.energy_wh) - 3)
            plc_tod = (pl.tod_s + offset) % 86400
            mode = {"off": peak.MODE_OFF, "auto": peak.MODE_AUTO}.get(mode_kind, sc["modes"][t])
            for ld, flag in zip(loads, sc["manual"][t]):
                ld.manual_shed = flag
            dim = sc["dim"][t]

            # what the PLC reads over Modbus
            e_now = (int(pl.energy_wh) + e_offset) % U32
            m = sc["meter"][t]
            if m == "ok":
                meter_held, meter_age = (pl.p_grid_kw, e_now), 0
            elif m == "off":
                meter_age += 1
            elif m == "frozen":
                meter_age = 0
            else:
                bad_p = {"bad": 9999.0, "nan": math.nan, "inf": math.inf, "huge": -1e12}[m]
                meter_held, meter_age = (bad_p, e_now), 0
            comm_fault = meter_age >= AGE_S
            p_read, e_read = meter_held

            for i, (ld, key) in enumerate(((wb1, "wb1"), (wb2, "wb2"))):
                st = sc[key][t]
                if st != "off":
                    wb_held[i] = pl.p_wb_kw[i]
                wb_age[i] = wb_age[i] + 1 if st == "off" else 0
                applied = pl.wb_applied_a[i]
                wb_diff[i] = wb_diff[i] + 1 if st != "off" and applied != wb_set[i] else 0
                ld.p_act_kw = wb_held[i]
                ld.available = wb_age[i] < AGE_S and wb_diff[i] < AGE_S
            if sc["sub"][t] == "ok":
                sub_held, sub_age = (pl.p_hp_kw, pl.p_comp_kw), 0
            else:
                sub_age += 1
            if sub_age >= AGE_S:
                hp.p_act_kw, comp.p_act_kw = hp.p_nom_kw, comp.p_nom_kw
            else:
                hp.p_act_kw, comp.p_act_kw = sub_held
            comp.force_on = not pl.pressure_ok

            before = [(ld.shed, ld.limited, ld.available, ld.force_on, ld.t_state_s)
                      for ld in loads]
            t_action_before = sh.t_action_s
            count_before = sh.shed_count
            index_before = iv.index

            rec, out = peak.cycle(iv, sh, loads, par, plc_tod, p_read, e_read,
                                  comm_fault, mode, dim)

            if check:
                # 1. finite values
                for name in ("energy_kwh", "pred_kw", "p_max_kw", "p_last_kw"):
                    if not math.isfinite(getattr(iv, name)):
                        fail(t, f"interval {name} = {getattr(iv, name)}")
                if not math.isfinite(sh.need_kw):
                    fail(t, f"need = {sh.need_kw}")
                if rec is not None and not all(math.isfinite(v) for v in rec.values()):
                    fail(t, f"record not finite: {rec}")

                sheds = restores = 0
                for i, (ld, (was_shed, was_lim, was_av, was_force, was_ts)) in enumerate(
                        zip(loads, before)):
                    if ld.shed == was_shed:
                        if was_lim and not ld.limited and mode == peak.MODE_AUTO:
                            # 3. a limited wallbox is released in restore order
                            for j in range(i + 1, 4):
                                if before[j][0] and before[j][2]:
                                    fail(t, f"{ld.name} released before shed {loads[j].name}")
                            if last_action is not None and t - last_action < par.step_delay_s:
                                fail(t, f"{ld.name} released {t - last_action} s after the last action")
                            last_action = t
                        continue
                    since = None if last_switch[i] is None else t - last_switch[i]
                    last_switch[i] = t
                    if ld.shed:
                        sheds += 1
                        # 2. min on time, force_on and availability
                        if since is not None and since < ld.min_on_s:
                            fail(t, f"{ld.name} shed after {since} s on (min {ld.min_on_s})")
                        if was_force:
                            fail(t, f"{ld.name} shed while forced on")
                        if mode == peak.MODE_AUTO and not was_av:
                            fail(t, f"{ld.name} shed while not available")
                        if mode == peak.MODE_OFF:
                            fail(t, f"{ld.name} shed in Off mode")
                    else:
                        restores += 1
                        if was_force:
                            continue                 # process demand overrides min off
                        if since is not None and since < ld.min_off_s:
                            fail(t, f"{ld.name} restored after {since} s off (min {ld.min_off_s})")
                        if mode != peak.MODE_AUTO:
                            continue
                        by_max_off = ld.max_off_s > 0 and was_ts + 1 >= ld.max_off_s
                        if not by_max_off:
                            if iv.fault != peak.F_NONE:
                                fail(t, f"{ld.name} restored in fallback")
                            for j in range(i + 1, 4):
                                if before[j][0] and before[j][2]:
                                    fail(t, f"{ld.name} restored before {loads[j].name}")
                    if mode == peak.MODE_AUTO and not (not ld.shed and was_force):
                        # one Auto action per step delay (process demand excepted)
                        if last_action is not None and t - last_action < par.step_delay_s:
                            fail(t, f"{ld.name} switched {t - last_action} s after the last action")
                        last_action = t
                if sh.shed_count - count_before != sheds:
                    fail(t, "shed count does not match")

                # fallback: blind need, and the next load goes as soon as allowed
                if mode == peak.MODE_AUTO and iv.fault != peak.F_NONE:
                    if sh.need_kw != peak.NEED_BLIND_KW:
                        fail(t, "fallback without blind need")
                    eligible = any(not s and av and not fo and ts + 1 >= ld.min_on_s
                                   for ld, (s, _, av, fo, ts) in zip(loads, before))
                    if (eligible and t_action_before + 1 >= par.step_delay_s
                            and sheds == 0 and restores == 0):
                        fail(t, "fallback did not shed an eligible load")

                # outputs
                for key in ("wb1_a", "wb2_a"):
                    a = out[key]
                    if not (a == 0 or 6 <= a <= 16):
                        fail(t, f"{key} = {a}")
                    if dim and a > par.wb_dim_a:
                        fail(t, f"{key} = {a} A while dimming")
                if (out["sg1"], out["sg2"]) not in ((True, False), (False, False)):
                    fail(t, f"SG Ready state {out['sg1']}:{out['sg2']}")
                if out["sg1"] != hp.shed or out["comp_block"] != comp.shed:
                    fail(t, "relay does not follow the shed flag")
                if mode == peak.MODE_AUTO:
                    up = [b > a for a, b in zip(prev_wb_set, (out["wb1_a"], out["wb2_a"]))]
                    if all(up):
                        fail(t, "both wallboxes raised in the same second")

                # §14a in the plant: one second for the signal to arrive
                if dim and dim_prev:
                    if pl.p_hp_kw > par.dim_kw + 1e-9:
                        fail(t, f"heat pump {pl.p_hp_kw} kW while dimming")
                    for i, key in enumerate(("wb1", "wb2")):
                        if sc[key][t] == "ok" and sc[key][t - 1] == "ok" \
                                and pl.p_wb_kw[i] > par.dim_kw + 1e-9:
                            fail(t, f"{key} {pl.p_wb_kw[i]:.2f} kW while dimming")

                # interval records
                if index_before >= 0:
                    true_e += pl.p_grid_kw * iv.dt_s / 3600
                if comm_fault or iv.fault != peak.F_NONE or jumped:
                    iv_fault = True
                if rec is not None:
                    key = rec["index"]
                    if key in seen:
                        fail(t, f"interval {key} recorded twice")
                    seen.add(key)
                    if rec["valid"]:
                        if iv_fault:
                            fail(t, f"interval {key} valid despite fault or clock step")
                        if abs(rec["energy_kwh"] - true_e) > 0.02 * abs(true_e) + 0.05:
                            fail(t, f"interval {key}: {rec['energy_kwh']:.3f} kWh recorded, "
                                    f"{true_e:.3f} kWh real")
                    true_e, iv_fault = 0.0, jumped
                if jumped or iv.index < index_before and index_before == 95:
                    seen.clear()                     # the clock really passes indices again
            if rec is not None:
                if rec["valid"]:
                    records.append(dict(rec, t=t, no_reserve=no_reserve))
                no_reserve = False
            no_reserve = no_reserve or sh.no_reserve

            # outputs to the plant: a wallbox that is off or stuck ignores them
            for i, key in enumerate(("wb1", "wb2")):
                wb_set[i] = out[f"{key}_a"]
                if sc[key][t] == "ok":
                    pl.write_wallbox(i, wb_set[i])
            prev_wb_set = [out["wb1_a"], out["wb2_a"]]
            pl.sg1, pl.sg2, pl.comp_block = out["sg1"], out["sg2"], out["comp_block"]
            pl.dim14a = dim
            dim_prev = dim
    return records


def compare_off_auto(sc, off, auto):
    """A valid Auto interval above the limit must have had F08 (no load left to
    shed). Returns the Auto intervals that ended higher than the same interval
    in Off: loads shed earlier catch up (a compressor refilling, a car charging
    later), which the manager cannot prevent once nothing is left to shed."""
    par = sc["par"]
    for r in auto:
        if r["p_avg_kw"] > par.limit_kw + 1e-6 and not r["no_reserve"]:
            raise Violation(f"seed {sc['seed']}: interval {r['index']} at {r['p_avg_kw']:.1f} kW "
                            f"with loads left to shed")
    off_at = {r["t"]: r["p_avg_kw"] for r in off}
    return [(r["index"], off_at[r["t"]], r["p_avg_kw"]) for r in auto
            if r["t"] in off_at and r["p_avg_kw"] > off_at[r["t"]] + 0.05
            and r["p_avg_kw"] > par.limit_kw]


def day(seed, n):
    """Returns the number of valid Off and Auto intervals and the rebound cases."""
    sc = make_scenario(seed, n)
    off = run(sc, "off")
    auto = run(sc, "auto")
    run(sc, "mixed")
    return len(off), len(auto), compare_off_auto(sc, off, auto)


# ---------------------------------------------------------------- Modbus fuzz

def expected_pdu(dev, pdu):
    """Independent model of the answers the simulator must give."""
    fc = pdu[0]

    def ex(code):
        return bytes([fc | 0x80, code])
    if fc not in (3, 4, 6, 16):
        return ex(1)
    if fc in (3, 4, 6):
        if len(pdu) != 5:
            return ex(3)
        addr, val = struct.unpack(">HH", pdu[1:5])
        if fc == 6:
            if addr >= len(dev.hr):
                return ex(2)
            if not dev.hr_ok(addr, val):
                return ex(3)
            return pdu
        regs = dev.hr if fc == 3 else dev.ir
        if not 1 <= val <= 125:
            return ex(3)
        if addr + val > len(regs):
            return ex(2)
        return bytes([fc, 2 * val]) + b"".join(struct.pack(">H", r) for r in regs[addr:addr + val])
    if len(pdu) < 6:
        return ex(3)
    addr, qty, count = struct.unpack(">HHB", pdu[1:6])
    if not 1 <= qty <= 123 or count != 2 * qty or len(pdu) != 6 + count:
        return ex(3)
    if addr + qty > len(dev.hr):
        return ex(2)
    values = struct.unpack(f">{qty}H", pdu[6:])
    if not all(dev.hr_ok(addr + i, v) for i, v in enumerate(values)):
        return ex(3)
    return struct.pack(">BHH", 16, addr, qty)


def random_pdu(rng):
    fc = rng.choice([3, 4, 6, 16, 16, 3, 4, 6, 0, 1, 5, 7, 17, 43, 0x83, 255])
    addr = rng.choice([0, 0, 1, 2, 3, 4, 5, 124, 65535, rng.randrange(65536)])
    if fc in (3, 4):
        qty = rng.choice([0, 1, 2, 4, 5, 125, 126, 65535, rng.randrange(1, 6)])
        pdu = struct.pack(">BHH", fc, addr, qty)
    elif fc == 6:
        pdu = struct.pack(">BHH", fc, addr, rng.choice([0, 5, 6, 16, 17, 65535]))
    elif fc == 16:
        qty = rng.choice([0, 1, 2, 123, 124])
        count = rng.choice([2 * qty, 2 * qty, 2 * qty + 1, max(0, 2 * qty - 1), 255])
        vals = bytes(rng.choice([0, 6, 16, 17, 255]) for _ in range(min(count, 246)))
        pdu = struct.pack(">BHHB", fc, addr, qty, count & 0xFF) + vals
    else:
        pdu = bytes([fc]) + bytes(rng.randrange(256) for _ in range(rng.randrange(8)))
    cut = rng.random()
    if cut < 0.08:
        pdu = pdu[:rng.randrange(1, len(pdu) + 1)]        # truncated
    elif cut < 0.14:
        pdu += bytes(rng.randrange(1, 4))                  # trailing bytes
    return pdu[:253]


class FuzzServer(mb.Server):
    def __init__(self, addr, device):
        super().__init__(addr, device)
        self.errors = []

    def handle_error(self, request, client_address):
        self.errors.append(sys.exc_info()[1])


def _recv(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


def fuzz_modbus(seed, frames):
    """Send random frames to one simulated wallbox. Returns the number of frames sent."""
    rng = random.Random(seed)
    dev = mb.make_devices()["wb1"]
    dev.ir[:] = [rng.randrange(65536) for _ in dev.ir]
    srv = FuzzServer(("127.0.0.1", 0), dev)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
    sock = None
    try:
        for k in range(frames):
            if sock is None:
                sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
            kind = rng.random()
            tid, unit = rng.randrange(65536), rng.randrange(256)
            pdu = random_pdu(rng)
            if kind < 0.80:                                     # well framed
                sock.sendall(struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu)
                head = _recv(sock, 7)
                if head is None:
                    raise AssertionError(f"seed {seed} frame {k}: no answer to {pdu.hex()}")
                rtid, pid, length, runit = struct.unpack(">HHHB", head)
                resp = _recv(sock, length - 1)
                want = expected_pdu(dev, pdu)
                if (rtid, pid, runit) != (tid, 0, unit) or resp != want:
                    raise AssertionError(f"seed {seed} frame {k}: {pdu.hex()} -> "
                                         f"{resp.hex() if resp else resp}, expected {want.hex()}")
                continue
            if kind < 0.85:                                     # bad protocol id
                head = struct.pack(">HHHB", tid, rng.randrange(1, 65536), len(pdu) + 1, unit)
            elif kind < 0.90:                                   # impossible length
                head = struct.pack(">HHHB", tid, 0, rng.choice([0, 1, 255, 300, 65535]), unit)
            else:
                head = None
            if head is not None:
                sock.sendall(head + pdu)
                try:
                    answered = _recv(sock, 1) is not None
                except ConnectionResetError:     # Windows resets when unread bytes are left
                    answered = False
                if answered:
                    raise AssertionError(f"seed {seed} frame {k}: bad header was answered")
            elif kind < 0.95:                                   # closed in the header
                sock.sendall(struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit)[:rng.randrange(1, 7)])
            else:                                               # closed in the PDU
                sock.sendall(struct.pack(">HHHB", tid, 0, len(pdu) + 20, unit) + pdu)
            sock.close()
            sock = None
        if srv.errors:
            raise AssertionError(f"seed {seed}: handler errors {srv.errors[:3]}")
        if not all(v == 0 or 6 <= v <= 16 for v in dev.hr):
            raise AssertionError(f"seed {seed}: invalid setpoint stored {dev.hr}")
    finally:
        if sock is not None:
            sock.close()
        srv.shutdown()
        srv.server_close()
    return frames


# ---------------------------------------------------------------- unittest

class Monkey(unittest.TestCase):
    def test_random_days(self):
        for seed in SEEDS[:2]:
            with self.subTest(seed=seed):
                day(seed, 12_000)


class ModbusFuzz(unittest.TestCase):
    def test_random_frames(self):
        fuzz_modbus(SEEDS[0], 1500)

    def test_stalled_client_is_dropped(self):
        dev = mb.make_devices()["meter"]
        srv = FuzzServer(("127.0.0.1", 0), dev)
        threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
        try:
            with mock.patch.object(mb, "IDLE_TIMEOUT_S", 0.2):
                with socket.create_connection(srv.server_address, timeout=2.0) as s:
                    s.sendall(b"\x00\x01\x00")          # half a header, then nothing
                    self.assertEqual(s.recv(1), b"")    # server closes the connection
            self.assertEqual(srv.errors, [])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    t0 = time.monotonic()
    for seed in SEEDS:
        n_off, n_auto, rebound = day(seed, 50_000)
        print(f"seed {seed}: 3 runs x 50,000 s ok, {n_off} valid Off and {n_auto} valid Auto "
              f"intervals ({time.monotonic() - t0:.0f} s)")
        for index, p_off, p_auto in rebound:
            print(f"  interval {index}: Auto {p_auto:.1f} kW, Off {p_off:.1f} kW, F08 active")
    for seed in SEEDS:
        fuzz_modbus(seed, 10_000)
        print(f"seed {seed}: 10,000 Modbus frames ok ({time.monotonic() - t0:.0f} s)")
