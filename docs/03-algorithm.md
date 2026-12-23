# Lastwaechter S7: Peak-load algorithm

Version 0.1, December 2026

The reference code is sim/peak.py. The PLC blocks "LW_Interval" and "LW_Shed"
follow it step by step, with the same names. The unit test
WorkedExample.test_three_steps in sim/test_peak.py checks the numbers in
section 4.

## 1. Timing

OB1 reads the system time (UTC) with RD_SYS_T and turns it into seconds of
the day (0-86399). Whenever that number changes, OB1 calls "LW_Interval" and
then "LW_Shed", so the logic runs once per clock second. Modbus polling runs
in every cycle in between.

The quarter hour index is seconds / 900 (integer division), so the intervals
start at :00, :15, :30 and :45 like the meter's. The PLC clock must be set by
NTP; a clock that is two minutes off shifts every interval by two minutes
against the meter (fault F10 only catches a clock that was never set).

Each 1-second power value is counted for the second that has just ended.
Each call counts as one second (dt = 1), because OB1
calls the blocks on every change of the clock second. Clock steps are
handled in step 1 below; spec section 10.1 gives the reasons.

## 2. Steps of "LW_Interval" (once per second)

1. Clock: step = (tod - previous tod + 86400) MOD 86400. The + 86400
   handles midnight.
   - step 1-10 s: normal.
   - step 0, or 86390-86399 (set back by up to 10 s): hold. The block works
     with the previous time until the clock has caught up.
   - anything else: a jump. The running interval becomes invalid. If the clock
     stays inside the same quarter hour, E and Count start again at 0.
   dt = 1.
2. Meter check, in this order:
   - no good Modbus read for 5 s: fault 1 (F01)
   - power not between -5 kW and 400 kW: fault 2 (F02). Written as
     NOT (P >= min AND P <= max), so a NaN also counts as out of range.
   - energy counter unchanged for 10 s while P > 1 kW: fault 3 (F03).
     A working meter's counter rises at least 1 Wh every 3.6 s at 1 kW.
   With a fault, the last good power value is used.
3. Energy: E = E + P x dt / 3600 (kWh), Count = Count + dt. Highest power and the valid flag
   are updated. The §14a seconds use the signal as it was at the previous
   call, since that is the state during the second just counted.
4. Interval change: if seconds / 900 differs from the stored index, the
   finished interval becomes a record (average = E / Count, with Count in
   hours: 0.25 h normally) and E and Count start again at 0. The new interval
   is valid unless it is the first after start-up or the clock jumped into it.
5. Prediction: P_pred = (E + P x (900 - Count) / 3600) / 0.25. All seconds not
   counted yet are taken at the present power: the ones still to come, and
   after a start or a jump also the ones before it.

## 3. Steps of "LW_Shed" (once per second, after "LW_Interval")

1. Timers: every load's time since its last switch and the time since the
   last action grow by dt.
2. §14a hold: while the signal is on, every load the PLC dims itself (the
   wallboxes) is marked Limited. In Off and Manual mode Limited is cleared as
   soon as the signal ends.
3. Any shed load whose process needs it now (ForceOn, low air pressure) comes
   back at once.
4. Off or Manual mode: each load follows its command (Off: all released,
   Manual: the HMI command), but only after its min on or min off time. End.
5. Auto mode, max off: if the last action was at least 10 s ago, the shed
   load with the highest order number that has been off for its max off time
   (and at least its min off time) comes back. One load per step.
6. Need: with a good meter value,
   P_need = (P_pred - P_target) x 900 / max(t_rem, 60 s),
   with P_target = 150 - 5 = 145 kW. Without a good value, P_need = 9999 kW
   (fallback: shed everything that may be shed).
7. If P_need > 0.1 kW (rounding band, spec section 6): find the first load in shed order that is not shed,
   answers on Modbus, is not forced on, has been on for its min on time and
   draws at least 0.5 kW (this last check is skipped in fallback). If there
   is none, set NoReserve (F08). If there is one and the last action was at
   least 10 s ago, shed it.
8. If P_need <= 0.1 kW: take the load with the highest order number that answers
   on Modbus and is either shed, or still Limited after the signal has ended.
   Room = (P_target - 10 kW - P_pred) x 900 / max(t_rem, 60 s).
   - Shed load: P_back = its nominal power, or 4.2 kW if it is a §14a device
     and dimming is on, or if it is still Limited. Restore it if
     Room >= P_back, its min off time has passed and the last action was at
     least 10 s ago.
   - Limited load: the step from 4.2 kW to full power adds
     P_nom - 4.2 kW (6.8 kW for a wallbox). Clear Limited if Room is at
     least that and the last action was at least 10 s ago.
   Otherwise wait.

The 10 s step delay matters. After a load goes off, the meter needs a few
seconds to show the lower power. Without the delay the manager would shed
all four loads before the first one had any effect.

## 4. Worked example

Setting: Auto mode, limit 150 kW, target 145 kW. All four sheddable loads are
running and are part of the grid power: wallbox 2 and wallbox 1 at 11 kW
each, the heat pump at 9 kW and the compressor at 22 kW. From 08:00:00 the
grid power is a steady 140 kW. At 08:07:30 the hardening furnace switches on
and the grid power jumps by 32 kW.

### 08:07:30

Elapsed 450 s, 450 s left. E = 140 kW x 450 s / 3600 =
17.5 kWh. P_pred = (17.5 + 140 x 450 / 3600) / 0.25 = 140.0 kW. Below the
target, nothing to do.

### 08:07:31

Elapsed 451 s, 449 s left. The first sample with the furnace
on: P = 172 kW.

    E      = 17.5 + 172 x 1 / 3600          = 17.548 kWh
    P_pred = (17.548 + 172 x 449 / 3600) / 0.25 = 156.0 kW
    P_need = (156.0 - 145) x 900 / 449      = 22.05 kW

Wallbox 2 is first in the order and draws 11 kW: shed (setpoint 0 A).

### 08:07:41

Elapsed 461 s, 439 s left. The grid power is now 161 kW.

    E      = 17.548 + 161 x 10 / 3600       = 17.995 kWh
    P_pred = (17.995 + 161 x 439 / 3600) / 0.25 = 150.51 kW
    P_need = (150.51 - 145) x 900 / 439     = 11.30 kW

Still too much: wallbox 1 is shed.

### 08:07:51

Elapsed 471 s, 429 s left. Grid power 150 kW.

    E      = 17.995 + 150 x 10 / 3600       = 18.412 kWh
    P_pred = (18.412 + 150 x 429 / 3600) / 0.25 = 145.15 kW
    P_need = (145.15 - 145) x 900 / 429     = 0.31 kW

Only 0.31 kW too much, but loads can only go off as a whole: the heat pump
is blocked (SG Ready state 1).

### 08:08:01

Elapsed 481 s, 419 s left. Grid power 141 kW.

    E      = 18.412 + 141 x 10 / 3600       = 18.803 kWh
    P_pred = (18.803 + 141 x 419 / 3600) / 0.25 = 140.86 kW
    P_need = (140.86 - 145) x 900 / 419     = -8.90 kW
    Room   = (145 - 10 - 140.86) x 900 / 419 = -12.58 kW

P_need is negative, so nothing more is shed. Room is negative, so nothing
comes back either. If the power stays at 141 kW, the quarter hour ends at
140.86 kW, below the limit of 150 kW. Without the manager it would have
ended at (17.5 + 172 x 450 / 3600) / 0.25 = 156.0 kW.

What follows: at 08:15:00 a new interval starts with P_pred = P = 141 kW.
Room is (135 - 141) < 0, so the three loads stay off while the furnace runs.
The heat pump comes back at 08:37:51 when its max off time of 30 min has
passed; if that pushes the prediction over the target, a wallbox (already
off) cannot help, so the compressor would be next.

## 5. Fallback example

The grid meter stops answering at 10:20:00. After 5 s without a good read,
F01 is set and P_need = 9999 kW. Wallbox 2 goes off at 10:20:05, wallbox 1 at
10:20:15, the heat pump at 10:20:25 and the compressor at 10:20:35, as long
as their min on times allow it. The compressor comes back after 10 min (max
off) or earlier if the air pressure falls below the minimum. The interval
energy keeps counting with the last good power value, and the record of
10:15-10:30 is marked invalid.
