# Lastwaechter S7: I/O list

Version 0.1, December 2026

The digital addresses follow the default layout of a CPU 1214C (14 digital
inputs, 10 digital outputs), as in Lichttest S7. The tag names are what the
program uses. Meter and wallbox values come over Modbus TCP, so no analog
inputs are needed.

## 1. Digital inputs

| Address | Tag | Meaning when 1 | Note |
|---------|-----|----------------|------|
| I0.0 | DI_14aDim | Grid operator requests dimming (§14a) | second contact of the coupling relay behind the control box |
| I0.1 | DI_CompPressOk | Air pressure above minimum | pressure switch, closed while OK, so a broken wire forces the compressor on |
| I0.2 | DI_BtnAck | Acknowledge button pressed | resets F07 |
| I0.3-I1.5 |  | spare | |

## 2. Digital outputs

| Address | Tag | Does when 1 | Note |
|---------|-----|-------------|------|
| Q0.0 | DQ_CompBlock | Holds the compressor off | coupling relay, normally closed contact in the compressor's release circuit: a stopped PLC releases the compressor |
| Q0.1 | DQ_HpSG1 | SG Ready contact 1 closed | |
| Q0.2 | DQ_HpSG2 | SG Ready contact 2 closed | always 0 in this version |
| Q0.3 | DQ_LampDim | Lamp "§14a dimming active" | |
| Q0.4 | DQ_LampShed | Lamp "load shed" | at least one load shed |
| Q0.5 | DQ_LampFault | Lamp "fault" | F01-F07, F10 |
| Q0.6 | DQ_AlarmRelay | Collective fault relay energised = no fault | to the building management system |
| Q0.7-Q1.1 |  | spare | |

All loads are released when the PLC outputs are off. A PLC stop therefore
ends any shedding, it does not block the plant.

## 3. SG Ready states

SG Ready is a label of the German heat pump association (BWP). The heat pump
has two potential-free inputs; the four combinations give four operating
states. Mapping as given by Bosch for its SG Ready heat pumps (checked
December 2026); the effect of each state is set in the heat pump.

| State | Contact 1 : Contact 2 | Meaning | Used here |
|-------|-----------------------|---------|-----------|
| 1 | 1 : 0 | Blocked | load shed |
| 2 | 0 : 0 | Normal operation | load not shed |
| 3 | 0 : 1 | Raised operation (higher setpoints) | no |
| 4 | 1 : 1 | Start command | no |

SG Ready blocking is not the same as §14a dimming. On some heat pumps
contact 1 and the EVU input are the same terminal (spec section 7). Check the
terminal plan of the chosen model.

## 4. Modbus TCP register map (example map)

This is an example map defined for this project and served by the Python
simulator (sim/modbus_sim.py). It is not the map of any real product. A real
meter or wallbox has its own map, often with 32-bit float values; then only
the decode region of "LW_Modbus" changes.

Register addresses are 0-based, as on the wire. 32-bit values use two
registers, high word first. All devices accept any unit identifier.

### 4.1 Grid meter, port 5020

| Register | Type | Name | Unit / scaling |
|----------|------|------|----------------|
| IR 0-1 | INT32 | total active power, import positive | W |
| IR 2-3 | UINT32 | active energy import counter | Wh |
| IR 4 | UINT16 | voltage L1 | 0.1 V (2300 = 230.0 V) |

### 4.2 Sub-meter, port 5021

| Register | Type | Name | Unit / scaling |
|----------|------|------|----------------|
| IR 0-1 | INT32 | active power channel 1, heat pump | W |
| IR 2-3 | INT32 | active power channel 2, compressor | W |
| HR 0 | UINT16 | simulation only: PLC output word (section 4.4) | bits |

### 4.3 Wallbox 1, port 5022, and wallbox 2, port 5023

| Register | Type | Name | Unit / scaling |
|----------|------|------|----------------|
| IR 0-1 | INT32 | charging power | W |
| IR 2 | UINT16 | status: 0 no car, 1 car connected, not charging, 2 charging | |
| IR 3 | UINT16 | current limit in use | A |
| HR 0 | UINT16 | current setpoint: 0 = pause, 6-16 = A per phase | A, other values rejected with exception code 03 |

If no setpoint is written for 30 s, the wallbox uses 6 A (failsafe current,
set at commissioning). The PLC writes the setpoint about once per second.

### 4.4 Simulation wiring word (sub-meter HR 0)

In PLCSIM the relays do not exist, so the PLC sends their states to the
simulator. In a real plant this register is not used ("LW_Data".SimWiring =
FALSE).

| Bit | Signal |
|-----|--------|
| 0 | DQ_CompBlock |
| 1 | DQ_HpSG1 |
| 2 | DQ_HpSG2 |
| 3 | DI_14aDim (stands in for the direct wire from the control box to the heat pump) |

## 5. Modbus jobs in the PLC

One MB_CLIENT instance per device, each with its own connection ID. Only one
request is active at a time. A round has 12 slots: every odd slot reads the
grid meter, the even slots run jobs 2-7 in turn. So a device that does not
answer delays the next meter read by one receive timeout (0.5 s), not by a
whole round. How long MB_CLIENT tries to open a connection to a device that
is switched off is not known yet; it is checked in PLCSIM (test T27).

| Job | Slot | Client | Connection ID | MB_MODE | Function code | Address | Length | Buffer in "LW_Comm" |
|-----|------|--------|---------------|---------|---------------|---------|--------|---------------------|
| 1 | 1, 3, 5, 7, 9, 11 | meter | 1 | 104 | 04 read input registers | 0 | 5 | BufMeter |
| 2 | 2 | sub-meter | 2 | 104 | 04 | 0 | 4 | BufSub |
| 3 | 4 | wallbox 1 | 3 | 104 | 04 | 0 | 4 | BufWb1 |
| 4 | 6 | wallbox 1 | 3 | 106 | 06 write single register | 0 | 1 | BufWb1W |
| 5 | 8 | wallbox 2 | 4 | 104 | 04 | 0 | 4 | BufWb2 |
| 6 | 10 | wallbox 2 | 4 | 106 | 06 | 0 | 1 | BufWb2W |
| 7 | 12 | sub-meter (simulation only) | 2 | 106 | 06 | 0 | 1 | BufSubW |

Rules:

- A job ends with DONE or ERROR. If neither comes within 1 s and the client
  is not busy, the job is counted as failed. A busy client is waited for, so
  a late reply can never be taken as the answer to the next job.
- Read and write jobs on the same client use separate buffers.
- Write slots 6 and 10 are skipped while that wallbox gives no good read
  (no answer for 5 s). Slot 12 is skipped outside the simulation.
- Jobs 3 and 5 also read IR 3 (current in use). If it differs from the
  setpoint for more than 5 s, F05 or F06 is set.

MB_MODE values 101-116 select the Modbus function code directly, with a
0-based address (Siemens application example 102020340, section 4.3). The
example only lists 103 and 116, so 104 and 106 must be confirmed in the TIA
Portal help.

Example IP addresses (simulator PC): 192.168.0.10, ports 5020-5023. In a real
plant each device has its own IP address and port 502.

## 6. Count check

- Digital inputs: 3 used of 14, 11 spare.
- Digital outputs: 7 used of 10, 3 spare.
- Analog inputs: none used.
- Modbus TCP connections: 4 (connection IDs 1-4).
- Modbus requests per round of 12 slots: 6 meter reads (30 registers),
  3 other reads (12 registers), 2 writes, plus 1 write in simulation.
