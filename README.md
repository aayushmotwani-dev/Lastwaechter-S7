# Lastwaechter S7

Peak-load manager for a small factory, programmed in IEC 61131-3 Structured
Text and running in CODESYS. It keeps the 15-minute average power at the grid
connection below a set limit by pausing wallboxes, blocking a heat pump
through SG Ready and delaying an air compressor, and it carries out the grid
operator's §14a EnWG dimming signal.

The program runs in the CODESYS simulation with an operator panel, automated
checks and a Unity 3D twin of the plant that it controls live. It has no
fieldbus connection there; meters and wallboxes are simulated. The same logic
is also written in Siemens SCL for an S7-1200 G2 (`plc/`), where it talks to the
devices over Modbus TCP. That version is not compiled in TIA Portal yet
([docs/tia-notes.md](docs/tia-notes.md)); its Modbus requests are tested against
a Modbus TCP server in Python.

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
| The PLC program in CODESYS with its operator panel, §14a active. The simple plant inside this project does not dim the heat pump, so it stays at 9 kW here. | The same panel during the meter fault: F01 in red, all four loads shed. |

## Result of one simulated day

![Replay of the simulated morning: power curve and the Auto panel](docs/demo.gif)

The simulated morning from 07:15 to 10:30: the load manager sheds the
wallboxes, the heat pump and the compressor to stay below 150 kW, then the
§14a window starts. Full replay from 05:30 to 13:00: [docs/demo.mp4](docs/demo.mp4).
Remake it with `python sim/replay.py --chrome <chrome.exe> --ffmpeg <ffmpeg.exe>`.

![Grid power over one simulated day, Off vs Auto](docs/day.svg)

One simulated factory day: without the load manager the highest 15-min average
is 160.4 kW, with it 140.9 kW, below the 150 kW limit.
Between 10:30 and 11:45 Auto draws more than Off: the two cars that were
held back during the morning peak catch up on charging. The energy is moved,
not lost; both cars are full by 12:00 in both runs. During the §14a window
both runs limit each wallbox and the heat pump to at most 4.2 kW.

![15-min average per interval, Off vs Auto](docs/intervals.svg)

The same day per quarter hour: Off is over the limit in 5 intervals, Auto in none.

## How the parts fit together

```
plc/*.scl + *.db + *.udt   the same logic in Siemens SCL, Modbus TCP with MB_CLIENT
  |
  |-- codesys/src/*.st     port to CODESYS ST, runs in the CODESYS simulation
  |      |                 with a simple simulated plant and operator panel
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

## Why it sheds this way

- The PLC acts on the predicted 15-minute average, not on the power of the
  moment. A short spike costs nothing; a high average costs money for a year.
- The fixed order is wallboxes, heat pump, compressor: a parked car can wait for
  hours, the air pressure cannot.
- When the grid meter fails, the PLC sheds everything it may. It cannot know how
  close the peak is, and a pause costs less than a new yearly peak.
- The §14a signal goes to the heat pump by wire as well, so it is dimmed even
  with the PLC in stop. The wallboxes fall back to 6 A by themselves.
- After dimming, the wallboxes come back one at a time. Both at once would add
  13.7 kW within a second.

Known limits: the log holds one day and is lost in a power cycle, and 6 A is
above 4.2 kW when the grid voltage is above 233 V
([spec, sections 7 and 10](docs/01-spec.md)).

## Status

Everything is tested in simulation only, with no real hardware. The CODESYS
program, the Python logic, the Modbus simulator and the Unity twin run. The
Siemens version is written and compared with `sim/peak.py` after each change,
but not compiled yet; the PLCSIM tests and the WinCC screens are not done.

## Folders

    docs/01-spec.md        what the system does: plant, limits, rules, faults
    docs/02-io-list.md     digital I/O, Modbus register map, count check
    docs/03-algorithm.md   the peak-load logic step by step with a worked example
    docs/04-test-plan.md   33 test cases for PLCSIM against the simulator
    docs/05-hmi.md         planned WinCC Unified screens, tags, alarm texts, colours
    docs/learn.md          background for readers new to Siemens and Modbus
    docs/testing.md        what the tests check and which bugs they found
    docs/tia-notes.md      Siemens version: importing, PLCSIM, instructions still to confirm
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
    codesys/               the SCL ported to CODESYS ST, with panel and checks, see its README
    unity/                 3D twin of the plant corner, replay or live with CODESYS, see UNITY-DEMO.md
    web/                   browser replay of three simulated days, see WEB.md

## Running

Python 3.12, standard library only. No packages to install.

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

    python -m unittest discover sim      # 87 tests, about 15 s
    python sim/test_monkey.py            # long run with random days, about 20 s

- The Python tests check the logic, the Modbus simulator and the charts.
  `sim/test_monkey.py` runs random days with meter faults, stuck wallboxes and
  clock steps, and checks the rules of the spec after every simulated second.
- `codesys\Test-PLC.cmd` runs the PLC program in the CODESYS simulation and
  compares it with the same expected values.
- `Start-Live.cmd test` runs the Unity twin against the CODESYS simulation.

What is checked, the bugs these tests found and the effects that remain:
[docs/testing.md](docs/testing.md).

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

## Tools

CODESYS V3.5 SP22 Patch 3 (integrated simulation), Unity 6000.3, Python 3.12
(standard library only), ffmpeg for the videos.

## License

MIT, see [LICENSE](LICENSE). The Poly Haven files in `unity/Assets/ThirdParty` are CC0 and keep their own license.
