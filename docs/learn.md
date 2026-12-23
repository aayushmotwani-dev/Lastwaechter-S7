# Lastwaechter S7: Learning guide

Background for readers who are new to PLC programming, load management or
Modbus. It uses the names of the Siemens version in plc/. The CODESYS version in
codesys/src has the same logic; codesys/README.md lists the differences.

## 1. What the project does in one paragraph

A factory pays its grid fee partly on the highest 15-minute average power of
the year. The PLC watches the grid meter every second, predicts where the
current quarter hour will end, and switches off loads that can wait
(wallboxes, heat pump, compressor) before the limit is crossed. It also
obeys the grid operator's §14a dimming signal. The program runs in the CODESYS
simulation; the logic is also tested in Python, second by second.

## 2. The files

| File | What it is |
|------|------------|
| docs/01-spec.md | What the system must do: plant, limits, rules, faults. Read this first. |
| docs/02-io-list.md | Every input, output and Modbus register with its address. |
| docs/03-algorithm.md | The peak-load logic step by step, with a worked example. |
| docs/04-test-plan.md | Planned tests of the Siemens version in PLCSIM. |
| sim/peak.py | The logic in Python, the reference for the PLC code. |
| sim/plant.py | A model of the factory: base load, compressor, heat pump, cars. |
| sim/modbus_sim.py | Modbus TCP server that shows the factory model to the PLC. |
| sim/test_*.py | Tests for the Python files above. |
| codesys/ | The PLC program in Structured Text, with its projects and checks. |
| plc/*.udt, *.db, *.scl | The Siemens version as text, to import into TIA Portal. |
| unity/, web/ | The 3D twin and the browser replay. |

## 3. The 15-minute average and why it costs money

Your electricity bill at home only counts kWh. A factory that uses more than
100,000 kWh a year usually has a load-profile meter (RLM). Its grid fee has two
parts: kWh used and the highest quarter-hour average power of the year, in
kW, times a price per kW (Leistungspreis). The meter averages the power over
fixed quarter hours: 08:00-08:15, 08:15-08:30 and so on.

Two consequences:

- A 2-minute spike of 200 kW in a quarter hour that otherwise runs at 100 kW
  gives an average of about 113 kW. Short spikes matter much less than long
  ones.
- One bad quarter hour in January sets the price for the whole year.

So the manager does not react to the momentary power. It reacts to the
predicted average: energy so far plus "present power x remaining time",
divided by 15 minutes. Late in the quarter hour, one extra kW for the rest
of the interval changes the average only a little, so the same excess needs
a bigger cut. The formula for P_need in docs/03-algorithm.md does exactly
that.

## 4. §14a EnWG in plain words

More wallboxes and heat pumps can overload local low-voltage grids. Since
2024 the deal is: new devices above 4.2 kW must accept that the grid
operator can dim them in an overload, and the owner pays lower grid fees in
return. Dim means "at most 4.2 kW from the grid per device", never off. The
signal comes from a control box (Steuerbox) next to the smart meter. Here it
is one relay contact: the heat pump gets it directly, the PLC reads a copy
and turns the wallboxes down to 6 A per phase (4.14 kW).

## 5. Modbus TCP in five minutes

Modbus is a simple request/response protocol from 1979, still used by almost
every meter, inverter and wallbox. Modbus TCP puts it into a TCP connection,
usually on port 502.

- The client (here the PLC) asks, the server (meter, wallbox) answers. A
  server never speaks on its own.
- Data sits in 16-bit registers. Input registers (IR) are read-only
  measurements, holding registers (HR) can also be written (setpoints).
- Each request names a function code: 03 read holding registers, 04 read
  input registers, 06 write one holding register, 16 write several.
- A 32-bit value such as power in W uses two registers. Which one comes
  first is up to the device maker; in this project the high word comes
  first.
- Every message starts with a 7-byte header (MBAP): transaction ID, protocol
  ID 0, length, unit ID. sim/modbus_sim.py builds and checks these bytes;
  test_modbus.py shows real frames.

On the S7-1200 the instruction MB_CLIENT does this. It needs a connection
description (TCON_IP_v4: IP address, port, connection ID) and a buffer for
the registers. It works in the background over several PLC cycles: you set
REQ, keep calling it every cycle, and one cycle later or many cycles later
DONE or ERROR comes back. That is why "LW_Modbus" is a small state machine
that runs one request at a time. Two details from a review of the first
version:

- A device that is switched off makes its request wait for the receive
  timeout. If the meter were read only once per round, two silent wallboxes
  could push the meter read past its 5 s fault time and raise a false F01.
  So the meter is read in every second slot.
- A job only ends when its client is no longer BUSY. Otherwise a late reply
  to a read could land in the buffer of the next write on the same client.
  Reads and writes also use separate buffers.

## 6. SCL, FB and UDT

SCL (Structured Control Language) is Siemens' version of IEC 61131-3
Structured Text. It reads like Pascal: `IF ... THEN ... END_IF;`, `:=` for
assignment, `//` for comments.

- A tag written with `#`, like `#Energy_kWh`, belongs to the block itself.
  A tag in quotes, like `"DI_14aDim"` or `"LW_Data".Mode`, is global.
- A UDT (PLC data type, here `.udt`) is a struct you define once and use
  many times. "LW_typeLoad" describes one load: its power, its timers, its
  shed flag. The load table is `Array[1..4] of "LW_typeLoad"`.
- An FB (function block) is code plus its own memory. The memory is an
  instance data block (instance DB), so values like the energy of the
  running quarter hour survive from one call to the next. "LW_Interval",
  "LW_Shed" and "LW_Modbus" are FBs. The `VAR` section is that memory,
  `VAR_TEMP` is scratch space that is lost after each call.
- OB1 ("Main") is the program the CPU runs again and again, typically every
  few milliseconds. Our OB1 calls "LW_Modbus" every cycle and the two logic
  FBs once per clock second.
- A timer like `TON` is itself an FB. `#TJob(IN := #Req, PT := T#1S)` starts
  timing when IN goes TRUE, sets Q after 1 s, and resets when IN is FALSE.

One thing that trips up people coming from Python: the PLC runs the whole
program in a loop, and outputs only change at the end of each cycle. So you
think about what happens over several cycles. Example from "LW_Modbus": REQ
must be FALSE for one cycle between two jobs, otherwise the client might not
see a new request.

## 7. How the Python simulator stands in for real devices

In a real plant the PLC talks to a meter at, say, 192.168.0.20:502 and to
each wallbox at its own address. In the test setup for the Siemens version, sim/modbus_sim.py runs on
the PC and opens four ports, 5020-5023, one per device. Behind them sits the
factory model from sim/plant.py, which moves forward one second per tick:

- The base load follows the shift plan with some noise.
- The compressor switches on at 7 bar and off at 8 bar. If the PLC holds it
  off, the pressure drops.
- The heat pump runs 20 of every 30 minutes unless SG Ready blocks it.
- Two cars arrive in the morning and charge until full at the current the
  PLC allows.

PLCSIM has no real relays, so the PLC writes its relay states into one extra
register of the simulator (the "wiring word"). The simulator then behaves as
if the wires were there. You can also pull a cable by typing `meter off`, or
make the meter report nonsense with `meter bad`, to test the fault handling.

## 8. Why the logic is written twice

Tests in a PLC simulation are slow: one quarter hour takes a while even with a
fast clock. So the logic is written in Python first (sim/peak.py) and tested
with unit tests in a few seconds. The PLC blocks copy it step by step with the
same names. When a check in the PLC simulation fails, you can run the same case
in Python and see whether the rule or the translation is wrong.

Unit tests only check the cases someone thought of. sim/test_monkey.py adds
two other kinds:

- Property tests (also called monkey tests here): a random day is generated
  from a seed, with random load steps, meter dropouts, stuck wallboxes,
  clock steps and §14a signals. After every simulated second the test checks
  rules that must always hold, for example "a load is never switched again
  before its min on time" or "a quarter hour is never recorded twice". The
  seed makes a failing day repeatable: run it again with the same number and
  the same failure appears. This found five bugs that no unit test had
  caught (docs/testing.md).
- Fuzz tests: thousands of random and broken Modbus frames are sent to the
  simulator, and each answer is compared with a small independent model of
  the Modbus rules. A real meter or wallbox will also see broken frames, and
  the PLC side must cope with whatever comes back.

To check that the tests are worth something, each rule was broken on purpose
once (for example `>=` changed to `>`), and a test failed every time.

## 9. German terms

| German | English | Where in this project |
|--------|---------|-----------------------|
| Lastmanagement, Spitzenlastmanagement | load management, peak shaving | the whole project |
| Leistungspreis | capacity price | spec section 2 |
| registrierende Leistungsmessung (RLM) | load-profile metering | spec section 2 |
| steuerbare Verbrauchseinrichtung | controllable consumer | spec section 7 |
| Sammelstörmeldung | collective fault signal | Q0.6 |
| Inbetriebnahme | commissioning | wallbox failsafe current |
| Netzbetreiber | grid operator | §14a |
