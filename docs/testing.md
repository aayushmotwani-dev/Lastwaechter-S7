# Lastwaechter S7: Tests

## Python tests

`python -m unittest discover sim` runs 87 tests in about 15 s: 58 for the
logic (worked example, shedding, §14a, meter checks, clock steps, alarms, edge
cases), 12 for the Modbus simulator, 3 short property and fuzz tests, 6 for
the charts, 6 for the replay, and 2 in `sim/test_e2e.py`. The first compares
the job table in the SCL with section 5 of the I/O list. The second starts
`modbus_sim.py` on 127.0.0.1 and runs the 12 slots of "LW_Modbus" three times,
with the function codes, addresses, lengths and ports read from the SCL and DB
sources, then decodes the answers as the SCL does and compares them with the
plant. A setpoint written in one plant second shows in IR 3 two plant seconds
later, inside the 5 s of F05/F06.

## Random days

`python sim/test_monkey.py` is the long run. For each of the seeds 11, 23,
37, 41 and 59 it builds a random 50,000 s scenario (random load steps
including PV export, meter dropouts, frozen and impossible meter values,
counter resets, stuck and silent wallboxes, §14a signals, some of them on a
quarter-hour boundary, clock steps of 1 s, 5 s, 1 h and 12 h in both
directions, random parameters) and runs it three times: Off, Auto, and with
random mode changes. After every second it checks:

- all values finite
- no switch before the min on or min off time (the low-pressure restore is
  the only exception, as in the spec)
- restores and §14a releases in reverse shed order; at most one Auto action
  per step delay
- in fallback: P_need = 9999, no restores except max off, the next load
  shed as soon as allowed
- wallbox setpoint 0 or 6-16 A, at most 6 A while dimming, never both
  raised in the same second
- heat pump and wallboxes at most 4.2 kW in the plant while dimming
- SG Ready only 1:0 or 0:0, relays follow the shed flags
- no quarter hour recorded twice; a valid record has no fault or clock step
  in it and matches the real energy of the plant
- a valid Auto quarter hour above the limit only when F08 was on in it

Then it sends 10,000 random and broken Modbus frames per seed to the
simulator and compares every answer with an independent model of the Modbus
rules. Runtime about 20 s. Seeds 100-199 were also run once with
0 violations.

## CODESYS and Unity (Windows)

- `codesys\Test-PLC.cmd` builds the CODESYS project and runs 82 checks in the
  simulation: 58 for the load logic, second by second with the same expected
  values as `sim/test_peak.py`, and 24 for the panel texts.
- `Start-Live.cmd test` runs the twin against the CODESYS simulation and ends
  with CLOSED LOOP PASS.
- 16 EditMode tests in the Unity project compare the twin with rows printed
  from the Python model and check that fans and the gauge needle turn in
  their plane. `LocalDemo\Lastwaechter.exe -verifyTwin` ends with TWIN PASS.

## Bugs these tests found

1. NaN from the meter passed the range check (F02) and made the energy NaN.
2. Two loads reaching their max off time together came back in the same
   second, ignoring the step delay.
3. A max off time shorter than the min off time restored a load too early.
4. The quarter hour after a clock jump started as valid although part of it
   was missing; a clock set back by 5 s over a boundary closed the same
   quarter hour twice.
5. After a start-up or a clock jump in the middle of a quarter hour the
   prediction counted the missing part as 0 kW: at 172 kW it said 86 kW and
   nothing was shed.
6. A clock step made the logic count up to 10 s in one real second, so min
   on and min off times could be cut short. Each call now counts 1 s.
7. At constant power exactly on the target, rounding gave P_need of
   +0.000000000002 kW (Python) or up to +0.07 kW (Real) and shed a load.
8. The §14a seconds per quarter hour were off by one at the start of the
   signal.
9. The Modbus simulator answered a function code 6 frame of the wrong length
   with exception 2 instead of 3, and kept a silent connection open forever.
10. A clock set back by 9 s added 9 s of energy to the quarter hour. The average
    was still divided by 15 minutes, so a constant 149 kW was stored as 150.7 kW
    and raised a false F07. The average now uses the seconds counted.
11. After a clock jump inside a quarter hour the prediction was wrong by the
    length of the jump: 115 kW instead of 172 kW after 300 s.
12. With a failed clock read the shedding block does not run, so a blocked
    compressor stayed off at low air pressure although F09 said "forced on".
    The output now follows the pressure switch directly.

## What remains

One effect stays: when the manager has run out of loads to shed (F08), loads
shed earlier can catch up in that quarter hour (a compressor refilling, a
car charging later). In 17 of the 100 extra seeds such a quarter hour ended
higher than without the manager, by up to 5.8 kW. The test reports these
cases instead of failing.

Break check: the code was changed on purpose in 68 ways (such as `>=`
to `>`, a removed condition, a missing `break`); each change made at least
one test fail, and every test failed for at least one change.

The SCL matches sim/peak.py line by line, with these intended differences:
"LW_Shed" has an extra output Target_kW for the HMI; the PLC computes in
32-bit Real instead of 64-bit floats (covered by the 0.1 kW band); and the
mapping in OB1 (availability from Modbus faults, sub-meter fallback,
pressure switch) is not in peak.py but is copied in the PLC model of
sim/test_monkey.py.
