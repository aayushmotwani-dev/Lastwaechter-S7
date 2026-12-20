# Lastwaechter S7

Peak-load manager for a small factory on a Siemens S7-1200 G2 (CPU 1214C G2).
It keeps the 15-minute average power at the grid connection below a set limit
by pausing wallboxes, blocking a heat pump through SG Ready and delaying an
air compressor, and it carries out the grid operator's §14a EnWG dimming
signal. Meters and wallboxes are read and set over Modbus TCP with MB_CLIENT.

A Python simulator stands in for the meters, the wallboxes and the factory, so
everything can be tested without hardware.

## Status

| Part | State |
|------|-------|
| Specification, I/O list, algorithm, test plan | written |
| Python reference logic (sim/peak.py) | done, 29 unit tests pass |
| Modbus TCP simulator (sim/modbus_sim.py, sim/plant.py) | done, 12 unit tests pass, tested on localhost only |
| PLC program (plc/) | written, not compiled yet: TIA Portal is not installed. Reviewed twice line by line against sim/peak.py. |
| PLCSIM tests (docs/04-test-plan.md) | not run yet |
| HMI | not started |

Every unit test was checked by breaking the code on purpose once (54 changes
such as `>=` to `>` or a removed condition); each change made at least one
test fail, and every test failed for at least one change.

## Folders

    docs/01-spec.md        what the system does: plant, limits, rules, faults
    docs/02-io-list.md     digital I/O, Modbus register map, count check
    docs/03-algorithm.md   the peak-load logic step by step with a worked example
    docs/04-test-plan.md   29 test cases for PLCSIM against the simulator
    docs/learn.md          background for readers new to Siemens and Modbus
    sim/peak.py            decision logic in Python, the reference for the SCL
    sim/plant.py           factory model; run it to simulate one day
    sim/modbus_sim.py      Modbus TCP server for four devices (function codes 3, 4, 6, 16)
    sim/test_*.py          unit tests
    plc/                   SCL, UDT and DB sources for TIA Portal, numbered in import order

## Running

Python 3.12, standard library only. No packages to install.

    python -m unittest discover sim      # all tests, about 4 s
    python sim/plant.py                  # one simulated day, with and without the manager
    python sim/modbus_sim.py             # Modbus server on 127.0.0.1:5020-5023
    python sim/modbus_sim.py --host 0.0.0.0 --speed 10 --start 07:30

Output of `python sim/plant.py`:

    Mode   Highest 15-min average   Intervals over limit   Shed events
    Off     160.4 kW at 08:00                5                   0
    Auto    140.9 kW at 08:15                0                  37

The simulator reads commands from the console: `meter off`, `meter on`,
`meter freeze`, `meter run`, `meter bad`, `meter good`, `sub off`, `wb1 off`,
`wb2 off` (and `on`), `status`, `quit`.

Listening on 0.0.0.0 lets PLCSIM reach the simulator. Windows Firewall asks
once whether Python may accept connections; allow it for private networks
only.

## Importing the PLC sources (later, with TIA Portal)

The files in plc/ are external source files. They are added under "External
source files" and turned into blocks with "Generate blocks from source", in
the order of their numbers: types, global DBs, the three FBs, instance DBs,
OB1. The PLC tags (I/O names) are created by hand from docs/02-io-list.md.

## PLCSIM and Modbus TCP

The PLC talks Modbus TCP to the simulator on the PC. Traffic between a
simulated CPU and the PC needs PLCSIM Advanced, which is part of the trial
licence; standard PLCSIM is not expected to pass it (to confirm when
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
6. RD_LOC_T: call form `#ret := RD_LOC_T(OUT => #now);` and the meaning of
   its return value. OB1 treats a negative value (16#8xxx) as an error,
   skips the per-second logic and sets F10. Local time needs the time zone
   set in the CPU.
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
