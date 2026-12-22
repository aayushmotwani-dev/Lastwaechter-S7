# Lastwaechter S7

Peak-load manager for a small factory on a Siemens S7-1200 G2 (CPU 1214C G2).
It keeps the 15-minute average power at the grid connection below a set limit
by pausing wallboxes, blocking a heat pump through SG Ready and delaying an
air compressor, and it carries out the grid operator's §14a EnWG dimming
signal. Meters and wallboxes are read and set over Modbus TCP with MB_CLIENT.

A Python simulator stands in for the meters, the wallboxes and the factory, so
everything can be tested without hardware.

![Unity twin driven by the CODESYS simulation](docs/twin-live.gif)

The 3D twin of the plant corner in Unity, driven live by the PLC program
running in the CODESYS simulation: normal load, §14a dimming of the
wallboxes, an extra 78 kW load that makes the PLC shed loads, an air leak
that forces the compressor on, and a grid meter fault. Which load runs, the
wallbox currents, the forecast and the alarms all come from the PLC. Full
recording at 1.5x speed: [docs/twin-live.mp4](docs/twin-live.mp4) (93 s).

## Try it

Nothing to install:

- Browser replay: [aayushmotwani-dev.github.io/Lastwaechter-S7/web](https://aayushmotwani-dev.github.io/Lastwaechter-S7/web/).
  Three simulated days at limits of 150, 140 and 160 kW, each with the load
  manager off and on, in German and English.
- Windows twin: download `Lastwaechter-Twin-Windows.zip` from
  [Releases](https://github.com/aayushmotwani-dev/Lastwaechter-S7/releases/latest),
  extract it and run `Lastwaechter.exe`. It replays the same three days in 3D.
  No Unity, CODESYS or Python needed. Windows may warn that the app is
  unsigned; choose "More info", then "Run anyway".

With CODESYS V3.5 SP22 Patch 3 (free from the CODESYS Store):

- Live twin: extract the zip into a folder `LocalDemo` next to
  `Start-Live.cmd` and run `Start-Live.cmd`. CODESYS builds the program, starts
  its simulation and opens the twin. The auto demo changes the plant every
  30 s; choose "By hand" to switch the extra load, §14a signal, air leak or
  meter fault yourself.
- Operator panel: open `codesys/Lastwaechter-HMI.project`, log in to the
  simulation, start, and open OperatorPanel.

With Python 3.12 (standard library only): `python sim/plant.py` simulates one
day with and without the load manager, `python -m unittest discover sim` runs
the tests.

## Pictures

| | |
|---|---|
| ![Twin, extra load](docs/twin-extra-load.jpg) | ![Twin, compressor forced on](docs/twin-compressor.jpg) |
| Extra load: the forecast is 177.9 kW against a 150 kW limit. The PLC has shed the loads it may shed and reports F08, no reserve left. | Air leak: the pressure fell below 6 bar, so the PLC runs the compressor although the quarter hour is tight (F09). |
| ![Twin, §14a dimming](docs/twin-14a.jpg) | ![Twin, meter fault](docs/twin-meter-fault.jpg) |
| §14a signal from the grid operator: both wallboxes are held at 6 A, about 4.1 kW each, below the 4.2 kW the rule allows. | Grid meter fault: the PLC has no valid power value, shows "--" and sheds one load after the other. |
| ![CODESYS panel, §14a dimming](docs/codesys-14a.png) | ![CODESYS panel, meter fault](docs/codesys-meter-fault.png) |
| The PLC program in CODESYS with its operator panel, §14a active. | The same panel during the meter fault: F01 in red, all four loads shed. |

## Result of one simulated day

![Replay of the simulated morning: power curve and the Auto panel](docs/demo.gif)

The simulated morning from 07:15 to 10:30: the load manager sheds the
wallboxes, the heat pump and the compressor to stay below 150 kW, then the
§14a window starts. Full replay from 05:30 to 13:00: [docs/demo.mp4](docs/demo.mp4).
Remake it with `python sim/replay.py --chrome <chrome.exe> --ffmpeg <ffmpeg.exe>`.

![Grid power over one simulated day, Off vs Auto](docs/day.svg)

One simulated factory day: without the load manager the highest 15-min average
is 160.4 kW, with it 140.9 kW, below the 150 kW limit.
Between 10:30 and 11:30 Auto draws more than Off: the two cars that were
held back during the morning peak catch up on charging. The energy is moved,
not lost; both cars are full by 12:00 in both runs. During the §14a window
both runs limit the wallboxes and the heat pump to 4.2 kW each.

![15-min average per interval, Off vs Auto](docs/intervals.svg)

The same day per quarter hour: Off is over the limit in 5 intervals, Auto in none.

## How the parts fit together

```
plc/*.scl + *.db + *.udt   Siemens S7 program (SCL, MB_CLIENT), waits for TIA Portal
  |
  |-- codesys/src/*.st     port to CODESYS ST, runs in the CODESYS simulation
  |      |                 with a simple simulated plant, 75 checks, operator panel
  |      '-- TCP 127.0.0.1 Start-Live.cmd: the twin is the plant, it sends the
  |                        load inputs, the PLC answers with relays, setpoints
  |                        and alarms
  |
  '-- sim/peak.py          the decision logic in Python, reference for the SCL
         |-- sim/plant.py  factory model, one day in seconds
         |-- sim/modbus_sim.py  Modbus TCP server for PLCSIM (meters, wallboxes)
         |-- web/          browser replay of three days
         '-- unity/        the same 3D twin as a replay (Start-Unity.cmd)
```

In live mode `Start-Live.cmd` starts CODESYS without its window and runs
`codesys/session.py`. That script builds the program, logs in to the
simulation, starts it and launches the twin. Each exchange is one simulated
second: the twin sends the plant inputs, `session.py` writes them into PLC
variables and answers with the PLC outputs. The PLC clock runs about five
times faster than real time. Details: [codesys/README.md](codesys/README.md).

## Status

| Part | State |
|------|-------|
| Specification, I/O list, algorithm, test plan | written |
| Python reference logic (sim/peak.py) | done, 54 unit tests pass |
| Modbus TCP simulator (sim/modbus_sim.py, sim/plant.py) | done, 12 unit tests and 2 end-to-end tests pass, tested on localhost only |
| Property and fuzz tests (sim/test_monkey.py) | done, see Tests |
| PLC program (plc/) | written, not compiled yet: TIA Portal is not installed. Compared line by line with sim/peak.py after each change. |
| CODESYS port (codesys/) | runs in the CODESYS simulation, 75 checks pass, operator panel |
| Unity twin (unity/) | replay and live with CODESYS, 16 EditMode tests pass |
| Browser replay (web/) | three simulated days, checked against a fresh model run |
| PLCSIM tests (docs/04-test-plan.md) | not run yet |
| HMI (docs/05-hmi.md) | screens specified, not built |

## Folders

    docs/01-spec.md        what the system does: plant, limits, rules, faults
    docs/02-io-list.md     digital I/O, Modbus register map, count check
    docs/03-algorithm.md   the peak-load logic step by step with a worked example
    docs/04-test-plan.md   33 test cases for PLCSIM against the simulator
    docs/05-hmi.md         WinCC Unified screens, tags, alarm texts, colours
    docs/learn.md          background for readers new to Siemens and Modbus
    sim/peak.py            decision logic in Python, the reference for the SCL
    sim/plant.py           factory model; run it to simulate one day
    sim/chart.py           draws that day as docs/day.svg and docs/intervals.svg
    sim/replay.py          frames of the morning as SVG, then docs/demo.mp4 and demo.gif
    sim/modbus_sim.py      Modbus TCP server for four devices (function codes 3, 4, 6, 16)
    sim/test_peak.py       unit tests of the logic
    sim/test_modbus.py     unit tests of the Modbus simulator
    sim/test_e2e.py        the PLC's Modbus job sequence against modbus_sim.py
    sim/test_monkey.py     property tests on random days, Modbus fuzzing
    sim/test_chart.py      the two charts are valid SVG and show the right numbers
    sim/test_replay.py     the replay panel against the plant.run_day records
    plc/                   SCL, UDT and DB sources for TIA Portal, numbered in import order
    codesys/               the SCL ported to CODESYS ST, 75 checks in the CODESYS simulation, see its README
    unity/                 3D twin of the plant corner, replay or live with CODESYS, see UNITY-DEMO.md
    web/                   browser replay of three simulated days, see WEB.md

## Running

Python 3.12, standard library only. No packages to install.

    python -m unittest discover sim      # all tests, about 18 s
    python sim/test_monkey.py            # long property and fuzz run, about 35 s
    python sim/plant.py                  # one simulated day, with and without the manager
    python sim/chart.py                  # the same day as docs/day.svg and docs/intervals.svg
    python sim/modbus_sim.py             # Modbus server on 127.0.0.1:5020-5023
    python sim/modbus_sim.py --host 0.0.0.0 --speed 10 --start 07:30

Output of `python sim/plant.py`:

    Mode   Highest 15-min average   Intervals over limit   Shed events
    Off     160.4 kW at 08:00                5                   0
    Auto    140.9 kW at 08:15                0                  37

The simulator reads commands from the console: `meter off`, `meter on`,
`meter freeze`, `meter run`, `meter bad`, `meter good`, `sub off`, `wb1 off`,
`wb2 off` (and `on`), `wb1 stuck`, `wb1 free` (same for wb2), `status`,
`quit`.

Listening on 0.0.0.0 lets PLCSIM reach the simulator. Windows Firewall asks
once whether Python may accept connections; allow it for private networks
only.

## Tests

`python -m unittest discover sim` runs 83 tests in about 18 s: 54 for the
logic (worked example, shedding, §14a, meter checks, clock steps, alarms, edge
cases), 12 for the Modbus simulator, 3 short property and fuzz tests, 6 for
the charts, 6 for the replay, and 2 in `sim/test_e2e.py`. The first
compares the job table in the SCL with section 5 of the I/O list. The second starts `modbus_sim.py` on 127.0.0.1
and runs the 12 slots of "LW_Modbus" three times, with the function codes,
addresses, lengths and ports read from the SCL and DB sources, then
decodes the answers as the SCL does and compares them with the plant. A
setpoint written in one plant second shows in IR 3 two plant seconds
later, inside the 5 s of F05/F06.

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
rules. Runtime about 35 s. Seeds 100-199 were also run once with
0 violations.

Other checks, run on Windows:

- `codesys\Test-PLC.cmd` builds the CODESYS project and runs 75 checks in the
  simulation: 55 for the load logic, second by second with the same expected
  values as `sim/test_peak.py`, and 20 for the panel texts.
- `Start-Live.cmd test` runs the twin against the CODESYS simulation and ends
  with CLOSED LOOP PASS.
- 16 EditMode tests in the Unity project compare the twin with rows printed
  from the Python model and check that fans and the gauge needle turn in
  their plane. `LocalDemo\Lastwaechter.exe -verifyTwin` ends with TWIN PASS.

Found and fixed in this round:

1. NaN from the meter passed the range check (F02) and made the energy NaN.
2. Two loads reaching their max off time together came back in the same
   second, ignoring the step delay.
3. A max off time shorter than the min off time restored a load too early.
4. The quarter hour after a clock jump started as valid although part of it
   was missing; a clock set back by 5 s over a boundary closed the same
   quarter hour twice (the earlier fix only covered 1 s).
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

## Importing the PLC sources (later, with TIA Portal)

The files in plc/ are external source files. They are added under "External
source files" and turned into blocks with "Generate blocks from source", in
the order of their numbers: types, global DBs, the three FBs, instance DBs,
OB1. Create the PLC tags (I/O names) by hand from docs/02-io-list.md first,
because OB1 uses them.

## PLCSIM and Modbus TCP

The PLC talks Modbus TCP to the simulator on the PC. Traffic between a
simulated CPU and the PC needs PLCSIM Advanced, which is part of the trial
license; standard PLCSIM is not expected to pass it (to confirm when
installing). Until then only the Python side runs.

## Siemens instructions used, and what has been checked

Checked against Siemens application example 102020340, "Modbus/TCP with
MB_CLIENT and MB_SERVER", V3.0 (07/2019):

- MB_CLIENT parameters REQ, DISCONNECT, MB_MODE (USInt), MB_DATA_ADDR (UDInt),
  MB_DATA_LEN (UInt), MB_DATA_PTR (Variant), CONNECT (Variant) and outputs
  DONE, BUSY, ERROR, STATUS (Word).
- REQ is level-controlled: requests are sent as long as it is TRUE.
- MB_MODE 101-116 selects the function code directly, with a 0-based address.
- One instance and one connection ID per server connection.
- TCON_IP_v4 fields: InterfaceId, ID (1-4095), ConnectionType 11 (TCP),
  ActiveEstablished, RemoteAddress.ADDR[1..4], RemotePort, LocalPort (0 = any).
- The data buffer may be in a global DB with optimized access.

Not checked yet (to confirm in the TIA Portal help or by compiling):

1. MB_MODE 104/106 not confirmed by Siemens docs; the example only lists
   103 and 116. Fallback: MB_MODE 0 with MB_DATA_ADDR 30001 (read input
   registers) and MB_MODE 1 with MB_DATA_ADDR 40001 (write holding register).
2. MB_CLIENT on the CPU 1214C G2 and its number of parallel connections.
3. The exact formal parameter names of MB_CLIENT in the TIA V21 version (the
   example shows them through a wrapper FB).
4. CONNECT and MB_DATA_PTR pointing into the global DB "LW_Comm", and DB start
   values for TCON_IP_v4 (HW_ANY, CONN_OUC) written as plain numbers.
5. InterfaceId 64 must match the HW ID of the 1214C G2 PROFINET port
   (device configuration, system constants).
6. RD_SYS_T and RD_LOC_T: call form `#ret := RD_SYS_T(OUT => #now);` and
   the meaning of the return value. OB1 treats a negative value (16#8xxx)
   as an error: for RD_SYS_T it skips the per-second logic and sets F10, for
   RD_LOC_T it stores the UTC time in the log instead. That RD_SYS_T returns
   UTC is also to be confirmed. Local time needs the time zone set in the
   CPU.
7. TON_TIME as the type of a multi-instance TON in SCL.
8. Conversions SHL, WORD_TO_DWORD, DWORD_TO_DINT, DWORD_TO_UDINT,
   DINT_TO_REAL, INT_TO_WORD, USINT_TO_DINT, DINT_TO_INT, and MIN/MAX with
   named parameters IN1/IN2.
9. VAR CONSTANT in an FB, RETURN inside a REGION, and the OB1 inputs
   Initial_Call and Remanence.
10. Source file format: TYPE in .udt, DATA_BLOCK in .db, and instance DBs
    declared in a source file.
11. Retentive memory: "LW_Data" is NON_RETAIN in this version, so HMI changes
    to Par and the log are lost at power-off. Decide in TIA which parts to
    make retentive.
12. MB_CLIENT receive timeout: LW_Modbus sets the static tag `Rcv_Timeout`
    of each instance to 0.5 (seconds, Real). The name and unit come from
    third-party descriptions, not from Siemens documents, and the defaults
    given there differ. If the tag does not exist, delete that region; the
    meter then needs a longer fault time than 5 s (test T27).
13. That BUSY of MB_CLIENT stays TRUE until a reply or the receive timeout,
    so LW_Modbus can wait for it before starting the next job.
14. WORD_TO_INT for the wallbox "current in use" register.
15. WinCC Unified: the control names in docs/05-hmi.md, and whether a
    discrete alarm can be triggered by a Bool tag or needs a Word and a bit
    number.
16. Rounding of the 32-bit Real energy sum: the 0.1 kW band (spec section 6)
    is based on a Python model of 32-bit arithmetic, not on the PLC.

## Facts and sources

- Capacity charge = capacity price x highest load of the year:
  §17 (2) StromNEV (gesetze-im-internet.de, checked December 2026).
- §14a EnWG rules (4.2 kW per device, direct control or EMS, scaling factor
  for large heat pumps): Bundesnetzagentur, "Integration von steuerbaren
  Verbrauchseinrichtungen" (checked December 2026).
- SG Ready contact combinations: Bosch Home Comfort glossary entry
  "SG Ready" (checked December 2026).
- The Modbus register map, the plant data and the grid price are examples
  made up for this project.

## License

MIT, see [LICENSE](LICENSE). The Poly Haven files in `unity/Assets/ThirdParty` are CC0 and keep their own license.
