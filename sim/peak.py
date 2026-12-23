"""Peak-load decision logic of Lastwaechter S7.

This is the reference for the PLC blocks. interval_step() mirrors
plc/03_LW_Interval.scl, shed_step() mirrors plc/04_LW_Shed.scl, alarms() and
outputs() mirror the alarm and output regions of plc/07_LW_Main.scl. Names and order of the steps
are kept the same so the two can be compared line by line.

Both step functions are called once per second of PLC clock time.
"""
from dataclasses import dataclass

INTERVAL_S = 900          # billing interval: fixed quarter hour on the clock
BIG_S = 1_000_000         # "long ago" for timers at start-up
NEED_BLIND_KW = 9999.0    # shed request while the grid meter value is unusable
NEED_EPS_KW = 0.1         # Real (32-bit) rounding of the energy sum gives up to
                          # 0.07 kW of need at constant power on the target

MODE_OFF, MODE_AUTO, MODE_MANUAL = 0, 1, 2
F_NONE, F_METER_COMM, F_METER_RANGE, F_METER_FROZEN = 0, 1, 2, 3


@dataclass
class Params:                 # mirrors UDT "LW_typeParams"
    limit_kw: float = 150.0   # peak limit for the 15-min average
    margin_kw: float = 5.0    # control target = limit - margin
    hyst_kw: float = 10.0     # restore only with this much room below target
    step_delay_s: int = 10    # wait between two switching actions
    t_rem_min_s: int = 60     # floor for the remaining time in the need formula
    p_useful_kw: float = 0.5  # a load drawing less is not worth shedding
    p_min_kw: float = -5.0    # plausible range of the grid power
    p_max_kw: float = 400.0
    frozen_s: int = 10        # energy counter stuck this long -> meter frozen
    dim_kw: float = 4.2       # §14a EnWG minimum per device
    wb_max_a: int = 16
    wb_dim_a: int = 6         # 3 x 230 V x 6 A = 4.14 kW, below 4.2 kW


@dataclass
class Load:                   # mirrors UDT "LW_typeLoad"
    name: str
    p_nom_kw: float           # power drawn when running, used to judge a restore
    min_on_s: int = 0
    min_off_s: int = 0
    max_off_s: int = 0        # 0 = no limit
    is_14a: bool = False
    plc_dims: bool = False    # the PLC sets the dimmed level itself (wallbox current)
    p_act_kw: float = 0.0
    available: bool = True
    force_on: bool = False    # process needs the load now (e.g. air pressure low)
    manual_shed: bool = False
    shed: bool = False
    limited: bool = False     # held at the dimmed level until there is room again
    t_state_s: int = BIG_S


def default_loads():
    """Plant loads in shed order. Index 0 here is index 1 in the PLC array."""
    return [
        Load("Wallbox 2", 11.0, min_on_s=120, min_off_s=60, is_14a=True, plc_dims=True),
        Load("Wallbox 1", 11.0, min_on_s=120, min_off_s=60, is_14a=True, plc_dims=True),
        Load("Heat pump", 9.0, min_on_s=600, min_off_s=300, max_off_s=1800, is_14a=True),
        Load("Compressor", 22.0, min_on_s=300, min_off_s=60, max_off_s=600),
    ]


@dataclass
class Interval:               # mirrors the static part of FB "LW_Interval"
    prev_tod: int = -1
    index: int = -1
    energy_kwh: float = 0.0
    p_max_kw: float = 0.0
    shed_at_start: int = 0
    dim_s: int = 0
    valid: bool = False
    p_last_kw: float = 0.0
    e_prev_wh: int = 0
    e_same_s: int = 0
    dim_prev: bool = False
    count_s: int = 0          # seconds counted in energy_kwh
    # outputs
    dt_s: int = 0
    elapsed_s: int = 0
    pred_kw: float = 0.0
    fault: int = F_NONE


def interval_step(iv, par, tod_s, p_kw, energy_wh, comm_fault, dim14a, shed_count):
    """Meter check, energy of the running quarter hour and its predicted average.

    Returns the record of the interval that just closed, or None.
    """
    # Clock. OB1 calls this once per change of the clock second, so one real
    # second has passed since the last call, whatever the clock now says.
    first = iv.prev_tod < 0
    step = 0 if first else (tod_s - iv.prev_tod + 86400) % 86400
    # set back by up to 10 s (or not moved): stay at the latest time seen until
    # the clock has caught up, so no quarter hour is closed twice
    hold = not first and (step == 0 or step >= 86400 - 10)
    # set by more than 10 s either way: the running interval is no longer complete
    jump = not first and 10 < step < 86400 - 10
    if hold:
        tod_s = iv.prev_tod
    iv.prev_tod = tod_s
    iv.dt_s = 1

    # Meter value check. A working meter's energy counter rises at least 1 Wh
    # every 3.6 s while more than 1 kW flows.
    if energy_wh == iv.e_prev_wh and p_kw > 1.0:
        iv.e_same_s += iv.dt_s
    else:
        iv.e_same_s = 0
    iv.e_prev_wh = energy_wh
    if comm_fault:
        iv.fault = F_METER_COMM
    elif not par.p_min_kw <= p_kw <= par.p_max_kw:    # also catches NaN
        iv.fault = F_METER_RANGE
    elif iv.e_same_s >= par.frozen_s:
        iv.fault = F_METER_FROZEN
    else:
        iv.fault = F_NONE
    if iv.fault == F_NONE:
        iv.p_last_kw = p_kw
    p = iv.p_last_kw

    # Integrate the last second(s) into the running interval
    if iv.index >= 0:
        iv.energy_kwh += p * iv.dt_s / 3600.0
        iv.count_s += iv.dt_s
        iv.p_max_kw = max(iv.p_max_kw, p)
        if iv.dim_prev:                 # the signal as it was during that second
            iv.dim_s += iv.dt_s
        if iv.fault != F_NONE or jump:
            iv.valid = False
    iv.dim_prev = dim14a

    # Interval change on the clock quarter hour
    record = None
    idx = tod_s // INTERVAL_S
    if idx != iv.index:
        if iv.index >= 0:
            record = {
                "index": iv.index,
                "energy_kwh": iv.energy_kwh,
                # over the seconds counted: 900, or a few more or less after a
                # small clock step
                "p_avg_kw": iv.energy_kwh / (iv.count_s / 3600.0),
                "p_max_kw": iv.p_max_kw,
                "shed_events": shed_count - iv.shed_at_start,
                "dim_s": iv.dim_s,
                "valid": iv.valid,
            }
        # complete unless this is the first interval after start-up or the
        # clock jumped into it (steps of up to 10 s cross one boundary at most)
        iv.valid = iv.index >= 0 and not jump
        iv.index = idx
        iv.energy_kwh = 0.0
        iv.count_s = 0
        iv.p_max_kw = 0.0
        iv.shed_at_start = shed_count
        iv.dim_s = 0
    elif jump:
        # clock set inside the quarter hour: start counting again
        iv.energy_kwh = 0.0
        iv.count_s = 0

    # Prediction of the interval average. Every second that was not counted, past
    # or still to come, is taken at the present power.
    iv.elapsed_s = tod_s % INTERVAL_S
    iv.pred_kw = (iv.energy_kwh + p * (INTERVAL_S - iv.count_s) / 3600.0) / 0.25
    return record


@dataclass
class Shedder:                # mirrors the static part of FB "LW_Shed"
    t_action_s: int = BIG_S
    shed_count: int = 0
    need_kw: float = 0.0
    no_reserve: bool = False


def _switch(sh, ld, shed):
    # inlined in the SCL at each place it is used
    ld.shed = shed
    ld.t_state_s = 0
    sh.t_action_s = 0
    if shed:
        sh.shed_count += 1


def shed_step(sh, loads, par, pred_kw, elapsed_s, meter_ok, mode, dim14a, dt_s):
    """Shed or restore at most one load per step_delay_s. Loads are in shed order."""
    # Timers
    sh.t_action_s = min(sh.t_action_s + dt_s, BIG_S)
    for ld in loads:
        ld.t_state_s = min(ld.t_state_s + dt_s, BIG_S)
    sh.no_reserve = False
    sh.need_kw = 0.0

    # §14a: the PLC holds its own dimmed loads at the dimmed level. After the
    # signal ends, Auto releases them one at a time below; Off and Manual at once.
    for ld in loads:
        if dim14a and ld.plc_dims:
            ld.limited = True
        elif mode != MODE_AUTO:
            ld.limited = False

    # Process demand comes first in every mode
    for ld in loads:
        if ld.force_on and ld.shed:
            _switch(sh, ld, False)

    # Off and Manual: follow the command, min on/off times still protect the equipment
    if mode != MODE_AUTO:
        for ld in loads:
            want = mode == MODE_MANUAL and ld.manual_shed and not ld.force_on
            if want and not ld.shed and ld.t_state_s >= ld.min_on_s:
                _switch(sh, ld, True)
            elif not want and ld.shed and ld.t_state_s >= ld.min_off_s:
                _switch(sh, ld, False)
        return

    # Auto: restore after the longest allowed off time, one load per step delay
    if sh.t_action_s >= par.step_delay_s:
        for ld in reversed(loads):
            if (ld.shed and ld.max_off_s > 0 and ld.t_state_s >= ld.max_off_s
                    and ld.t_state_s >= ld.min_off_s):
                _switch(sh, ld, False)
                break

    # Auto: power to take off now so that the interval average meets the target
    t_rem = max(INTERVAL_S - elapsed_s, par.t_rem_min_s)
    target = par.limit_kw - par.margin_kw
    if meter_ok:
        sh.need_kw = (pred_kw - target) * INTERVAL_S / t_rem
    else:
        sh.need_kw = NEED_BLIND_KW

    if sh.need_kw > NEED_EPS_KW:
        # Auto: shed the first load in order that may go off and draws power
        cand = None
        for ld in loads:
            if (not ld.shed and ld.available and not ld.force_on
                    and ld.t_state_s >= ld.min_on_s
                    and (ld.p_act_kw >= par.p_useful_kw or not meter_ok)):
                cand = ld
                break
        sh.no_reserve = cand is None
        if cand is not None and sh.t_action_s >= par.step_delay_s:
            _switch(sh, cand, True)
    else:
        # Auto: restore the most important shed or still limited load
        # (reverse order) if it fits
        cand = None
        for ld in reversed(loads):
            if ld.available and (ld.shed or (ld.limited and not dim14a)):
                cand = ld
                break
        if cand is not None:
            headroom = (target - par.hyst_kw - pred_kw) * INTERVAL_S / t_rem
            if cand.shed:
                if (dim14a and cand.is_14a) or cand.limited:
                    p_back = min(cand.p_nom_kw, par.dim_kw)
                else:
                    p_back = cand.p_nom_kw
                if (sh.t_action_s >= par.step_delay_s and cand.t_state_s >= cand.min_off_s
                        and headroom >= p_back):
                    _switch(sh, cand, False)
            elif sh.t_action_s >= par.step_delay_s and headroom >= cand.p_nom_kw - par.dim_kw:
                # from the dimmed level back to full power
                cand.limited = False
                sh.t_action_s = 0


def alarms(meter_fault, sub_fault, wb1_fault, wb2_fault, closed_over, f07_before, ack,
           no_reserve, comp_forced_on, clock_ok, year, dim14a):
    """"LW_Data".Alarm, F01-F10 and M01. any_fault drives the fault lamp and
    the collective fault relay."""
    a = {"F01": meter_fault == F_METER_COMM,
         "F02": meter_fault == F_METER_RANGE,
         "F03": meter_fault == F_METER_FROZEN,
         "F04": sub_fault,
         "F05": wb1_fault,
         "F06": wb2_fault,
         "F07": closed_over or (f07_before and not ack),   # latched until acknowledged
         "F08": no_reserve,
         "F09": comp_forced_on,
         "F10": not clock_ok or year < 2025,
         "M01": dim14a}
    a["any_fault"] = any(a[k] for k in ("F01", "F02", "F03", "F04", "F05", "F06", "F07",
                                        "F10"))
    return a


def outputs(loads, par, dim14a):
    """Setpoints and relay states. §14a dimming applies in every mode."""
    wb2, wb1, hp, comp = loads

    def wb_current(ld):
        if ld.shed:
            return 0
        if dim14a or ld.limited:
            return min(par.wb_max_a, par.wb_dim_a)
        return par.wb_max_a

    return {
        "wb1_a": wb_current(wb1),
        "wb2_a": wb_current(wb2),
        "sg1": hp.shed,          # SG Ready state 1 (1:0) = blocked
        "sg2": False,            # state 2 (0:0) = normal operation
        # not only through shed_step(): that waits for the next clock second
        "comp_block": comp.shed and not comp.force_on,
    }


def cycle(iv, sh, loads, par, tod_s, p_kw, energy_wh, comm_fault, mode, dim14a):
    """One second of the PLC program: what OB1 does when the clock second changes."""
    record = interval_step(iv, par, tod_s, p_kw, energy_wh, comm_fault, dim14a,
                           sh.shed_count)
    shed_step(sh, loads, par, iv.pred_kw, iv.elapsed_s, iv.fault == F_NONE,
              mode, dim14a, iv.dt_s)
    return record, outputs(loads, par, dim14a)
