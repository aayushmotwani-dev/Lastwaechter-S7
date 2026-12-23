# Lastwaechter | CODESYS simulation

A port of the Siemens SCL in `plc/` to CODESYS Structured Text. It runs in the
integrated simulation of CODESYS V3.5 SP22 Patch 3 only. There is no Modbus TCP
connection and no real equipment. The meter values come from a simple simulated
plant in PLC_PRG.

## Files

| File | Purpose |
|---|---|
| `src/*.st` | The Structured Text source, one file per POU or type |
| `Lastwaechter.project` | Built from `src`, open this one in the IDE |
| `Lastwaechter-HMI.project` | The same program plus the native operator panel |
| `OperatorPanel.export` | Copy of the panel that Build.cmd draws from `panel.py` |
| `Build.cmd`, `build.py` | Build both projects from an empty standard project |
| `Test-PLC.cmd`, `test_simulation.py` | Run the scenario checks in the simulation |
| `session.py` | Live link to the Unity player, started by `../Start-Live.cmd` |

`src` is the source and the projects are generated from it. `build.py` creates
an empty project with a CODESYS Control Win V3 x64 device, an application with
the Standard library, a MainTask (cyclic, 10 ms) that calls PLC_PRG, and the
POUs and types from `src`. Edit `src`, close the projects in the IDE, then run
`Build.cmd`. The build stops on any compile error or warning.

## First run by hand

1. Open `Lastwaechter.project`, check Online > Simulation, log in and start.
2. Watch `secOfDay`, `Meters.GridP_kW`, `IntervalFB.Pred_kW`, `ShedFB.Need_kW`
   and `LW_Data.Loads`. A pulse every `Period` (100 ms) is one simulated
   second.
3. Change `Base_kW` from 87 to 165. `DQ_LampShed` comes on and the loads are
   shed one at a time. Set it back to 87.
4. `DI_14aDim` TRUE limits both wallboxes to 6 A.
5. `PauseClock` stops the simulated clock, `StepOnce` advances it by one
   second. `ManualMeter` stops the simulated meter values, so you can write
   `Meters` yourself.

Fault switches in PLC_PRG: `Meters.MeterFault`, `Meters.SubFault`,
`Meters.Wb1Fault`, `Meters.Wb2Fault` (device does not answer), `FreezeMeter`
(energy counter stuck), `MeterNaN`, `Wb1Stuck`, `Wb2Stuck` (wallbox keeps its
old current limit), `ClockFail`, `SimYear`.

## Tests

`Test-PLC.cmd` copies the project to a temporary folder, builds it, logs in to
the simulation and runs 82 checks: 58 for the load logic and 24 for the panel
texts. With the clock paused, each step is one simulated second, so the checks
follow the tests in `sim/test_peak.py`, named in the log, second by second and
with the same expected values:

- prediction of the interval average from the present power (100.0 kW)
- clock set back 6 s over a quarter-hour boundary: held, no record closed twice
- staggered release after the §14a signal: wallbox 1 at once, wallbox 2 10 s
  later
- F05, F06: wallbox does not take over the setpoint for 5 s
- min off time 60 s and min on time 120 s, to the second (Manual mode)
- F10 for a failed clock read and for a year before 2025
- NaN from the meter: F02 and the prediction holds the last good value
- a full UTC quarter hour over the limit with a clock correction of -9 s in it:
  record with index, valid, 163.0 kW average, F07 latched until acknowledged
- low air pressure while the clock read fails: compressor released
- max off time 600 s of the compressor while the need is still above zero, F08
- with the clock running: dimming, F01, F03, shedding at 165 kW base load,
  pressure override with F09

The result is in `last-test.log`.

## Verification

Last run on 23 December 2026, integrated simulation only:

- `Build.cmd`: both projects 0 errors, 0 warnings.
- `Test-PLC.cmd`: 82 of 82 checks passed.
- Break check (22 December): with the hold window in `LW_Interval` changed
  from 10 s to 5 s, the run failed at `IntervalFB.Elapsed_s` (899 instead of
  5: the clock went back into the previous quarter hour). The line was
  restored and the run passed again.

Siemens compilation, PLCSIM, Modbus devices and real hardware are not covered
by this.

## Differences from the Siemens version

- `LW_Interval` and `LW_Shed` are the same logic line by line. `MIN` and `MAX`
  take positional inputs.
- OB1 and the plant simulation are one program, PLC_PRG. The global DBs are
  structs in PLC_PRG with the same start values. `LW_Data.Log` is called
  `LW_Data.Records`, because `LOG` is a standard function in CODESYS.
- `LW_Modbus` (`MB_CLIENT`, `TCON_IP_v4`) is not ported. `Meters` holds the
  values the block would deliver. Its fault bits are set directly, without the
  5 s age timers. The 5 s setpoint takeover check of the wallboxes is kept: the
  simulated wallboxes report the current in use, and `Wb1Stuck`, `Wb2Stuck`
  freeze it.
- `RD_SYS_T` is not available here. `secOfDay` is a simulated UTC time of day,
  `ClockFail` stands for a failed clock read and `SimYear` for the year check
  of F10. `RD_LOC_T` is not used: `EndTime` of a record is the simulated time
  of day, a `TIME`, not a `DTL`.
- The simulated plant is simpler than `sim/plant.py`: a constant base load
  (`Base_kW`), the heat pump at 9 kW and the compressor at 22 kW unless
  blocked (the §14a signal does not dim this heat pump; in live mode the twin
  does it), and each wallbox at 0.6875 kW per ampere of its current limit.

## Live link

`../Start-Live.cmd` runs `session.py` in the CODESYS script runtime. It copies
the project to a temporary folder, adds one string `UnityState` that is filled
in a single PLC scan, builds, logs in to the simulation and starts
`LocalDemo/Lastwaechter.exe -livePort <port> -screen-fullscreen 0 -logFile
<file>`, plus `-testLoop` for `Start-Live.cmd test`.

Protocol, lock-step over TCP on 127.0.0.1:

- `session.py` listens on the port it passes with `-livePort`. The player
  connects once and keeps the connection.
- The player sends one line: integers separated by one space, ending in `\n`:
  `gridW compW hpW wb1W wb2W energyWh dim14a pressureOk meterFault limitKW ack`.
  Powers are in W, the four flags are 0 or 1. `ack` is the acknowledge button
  I0.2 (`DI_BtnAck`), 1 for one exchange; it clears a latched F07.
- `session.py` takes the load powers from the line. It replaces the player's
  base load with the base load of `sim/plant.py` (`BASE_PROFILE`) at the PLC's
  time of day; anything the player adds above its own 87 kW base, such as its
  "Extra load" button, stays as an extra load. It integrates its own energy
  counter from the first `energyWh`. Then it writes the values, advances the
  PLC clock by one second (`StepOnce`) and answers with one line of 26 values:
  `secOfDay GridP_kW Pred_kW CompBlock HpSG1 Wb1Set_A Wb2Set_A LampDim
  LampShed LampFault GridE_Wh F01 F02 F03 F04 F05 F06 F07 F08 F09 F10
  Elapsed_s Energy_kWh PAvg_kW Valid PlcMs`. F01 to F10 are the bits of
  `LW_Data.Alarm`. `Elapsed_s` and `Energy_kWh` are the running quarter hour in
  `IntervalFB`; the twin shows `Energy_kWh * 3600 / Elapsed_s` as the average
  so far. `PAvg_kW` and `Valid` are `IntervalFB.Record`, the last closed
  quarter hour. The PLC keeps no day peak, so the twin keeps the highest valid
  closed quarter it has seen. Booleans are 0 or 1, powers are decimals with a
  point.
- `UnityState` is a STRING(255). The longest reply of the run is written to the
  log; the test fails if it reaches 255 characters (94 in the last run).
- The player sends the next line only after it has the answer. The session ends
  when the player closes the connection or exits. If no line arrives for 35 s,
  the session stops with an error.

Timing: one exchange is one simulated second and takes about 200 ms on the
development PC, so the PLC clock runs about five times faster than real time.
The panel shows the measured rate. The live day starts at 07:00, when the base
load of the profile is 120 kW. `secOfDay` is the simulated time; `PlcMs` is
the PLC uptime in ms at the moment of the answer.

If `LIVE_PLAYER` is set, that program is started instead of the Unity player,
to test the link without Unity. The log is `live.log`, or
`closed-loop-test.log` in test mode.

## Native operator panel

Open `Lastwaechter-HMI.project`, log in to the simulation, start and open
Application > OperatorPanel (1000 x 760 pixels).

| Area | Shows |
|---|---|
| Header | Mode (OFF, AUTO, MANUAL) and the simulated time |
| Alarm | The most important active alarm, red for F01 to F07 and F10, yellow for F08, grey for F09 and M01, with the number of further alarms |
| Next step | What to do now, e.g. `Read the log to find what ran, then press Acknowledge F07.` |
| 15-minute average | Forecast with `BELOW LIMIT` or yellow `ABOVE LIMIT`, target, peak limit (click to change, 50 to 400 kW), grid power, power to take off, time in the quarter hour, last quarter hour with `VALID`/`INVALID`, shed actions |
| Loads | Per load in shed order: name, state (`[#] ON`, `[ ] SHED`, `[#] LIMITED 6 A`, `FORCED ON (pressure low)`, red `NO CONTROL`), power and time in this state; set current of both wallboxes |
| Alarms | F01 to F10 and M01 with their text; an active one turns red or yellow (grey frame for F09 and M01) and reads `ACTIVE` |
| Controls | Switches `§14a dimming signal: off/ON` and `Air pressure: OK/LOW`, push button `Acknowledge F07`, base load field (click to change) |
| Fault simulation | Switches for grid meter fault (F01), freeze meter (F03), wallbox 1 fault (F05), wallbox 2 fault (F06) and the simulated clock (running/PAUSED) |

Build.cmd draws the panel from `panel.py` (the list `LAYOUT`: position, size,
text, variable and colour of every element) and saves a copy to
`OperatorPanel.export`. To change the panel, edit `LAYOUT` and run Build.cmd.
The texts come from the program `PanelText` (`src/PanelText.st`). It only reads
PLC_PRG, so the peak load logic does not depend on it. `test_simulation.py`
checks the texts for several states.

Look: grey background (ISA-101). Colour only for an abnormal state: red with a
white square for a fault, yellow with a black circle for a warning. Every state
is also written as a word. Fields you can type into have a dark frame and a
note such as "click to change".

Project Environment dialog: Build.cmd opens the saved HMI project again with all
updates (visualization profile, symbols, libraries), saves it and checks that a
second open finds nothing to update (build.log: `updates on second open:
False`). So the dialog and the changed mark (*) should not appear on opening.
If they still do, choose "Set all to newest" and save once.

