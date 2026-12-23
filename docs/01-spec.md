# Lastwaechter S7: Specification

Version 0.1, December 2026

## 1. Purpose

Lastwaechter S7 is a peak-load manager (Lastmanagement, Spitzenlastmanagement)
for a small factory. It keeps the 15-minute average power at the grid
connection below a set limit by switching off or delaying loads that can wait,
and it carries out the grid operator's dimming signal under §14a EnWG.

The program runs in the CODESYS simulation, with a simulated plant in place of
the meters and wallboxes. The same logic is written in SCL for a Siemens
S7-1200 G2 (CPU 1214C G2) that reads them over Modbus TCP; it has not been
compiled in TIA Portal yet. For that version a Python program on the PC plays
the meters and the wallboxes.

## 2. Why the 15-minute peak costs money

Customers with a load-profile meter (registrierende Leistungsmessung, RLM) pay
a grid fee with two parts: an energy price per kWh and an annual capacity
price per kW (Leistungspreis). Under §17 (2) StromNEV the capacity charge is
the capacity price times the highest load of the year (Jahreshöchstleistung).
The meter records the average power of every quarter hour, and the quarter
hours are fixed on the clock (00:00-00:15, 00:15-00:30, ...). One bad quarter
hour sets the capacity charge for the whole year.

Example (example price, real prices are on the grid operator's price sheet):
at 100 EUR/kW per year, a peak of 160 kW instead of 145 kW costs
15 kW x 100 EUR/kW = 1500 EUR per year.

A short spike does little harm. What counts is the energy within the quarter
hour. The manager therefore predicts the average of the running quarter hour
and acts only when that prediction is above the target.

## 3. The plant

All values are example values for a small metalworking shop with one
low-voltage grid connection.

| Item | Power | Interface | Can be shed? |
|------|-------|-----------|--------------|
| Grid meter at the connection point | measures total power and energy | Modbus TCP | no |
| Sub-meter, 2 channels (heat pump, compressor) | measures both loads | Modbus TCP | no |
| Wallbox 1 (staff car) | 11 kW (16 A, 3 phases) | Modbus TCP, current setpoint | yes |
| Wallbox 2 (pool car) | 11 kW (16 A, 3 phases) | Modbus TCP, current setpoint | yes |
| Heat pump, offices | 9 kW electrical | SG Ready, 2 relay contacts | yes, limited time |
| Air compressor with tank | 22 kW | release contact | yes, limited time |
| Machines, lighting, IT | 35-120 kW | none | no (base load) |

The base load follows the shift: 35 kW at night, 95 kW in the day shift and
about 120 kW from 07:00 to 09:00 while the hardening furnace heats up.
Without load management the highest quarter hour of the simulated day is
about 160 kW.

## 4. Limits and parameters

All parameters are in the data block "LW_Data".Par and can be changed on the
HMI. The Python reference uses the same defaults (sim/peak.py, Params).

| Parameter | Default | Meaning |
|-----------|---------|---------|
| Limit_kW | 150 kW | peak limit for the 15-min average |
| Margin_kW | 5 kW | the manager aims at Limit - Margin = 145 kW |
| Hyst_kW | 10 kW | a load comes back only with this much room below the target |
| StepDelay_s | 10 s | at most one switching action per 10 s |
| TRemMin_s | 60 s | floor for the remaining time in the need formula |
| PUseful_kW | 0.5 kW | a load drawing less is not shed (nothing to gain) |
| PMin_kW / PMax_kW | -5 / 400 kW | plausible range of the grid power. With a PV system, set PMin_kW below minus its peak power, otherwise export raises F02 |
| Frozen_s | 10 s | meter counter stuck this long counts as frozen |
| Dim_kW | 4.2 kW | §14a minimum per device |
| WbMax_A / WbDim_A | 16 A / 6 A | wallbox current: normal / while dimmed |

The margin covers meter tolerance and the delay between a decision and the
load actually going off.

## 5. Prediction rule

Every second the PLC adds the grid power to the energy of the running quarter
hour and predicts its average, assuming the present power stays until the end:

    P_pred = (E_so_far + P_now x t_remaining) / 15 min

From the prediction it computes how much power must go off now so that the
average ends at the target:

    P_need = (P_pred - P_target) x 900 s / t_remaining

The closer the end of the quarter hour, the more a given excess counts.
t_remaining is held at 60 s or more so that P_need stays finite in the last
seconds. If the PLC starts, or its clock jumps, in the middle of a quarter
hour, E_so_far of the part before is unknown; that part is counted at P_now
(section 10.1). docs/03-algorithm.md shows the steps with numbers.

## 6. Shedding order and restoring

Loads are shed in a fixed order, one at a time, at most one action per
StepDelay_s. The meter needs a few seconds to show the effect of each step.

| Order | Load | Shed means | Min on | Min off | Max off |
|-------|------|------------|--------|---------|---------|
| 1 | Wallbox 2 | current setpoint 0 A (pause) | 120 s | 60 s | none |
| 2 | Wallbox 1 | current setpoint 0 A (pause) | 120 s | 60 s | none |
| 3 | Heat pump | SG Ready state 1 (blocked) | 600 s | 300 s | 1800 s |
| 4 | Compressor | release contact open | 300 s | 60 s | 600 s |

Why this order: a parked car has hours left to charge. The building and the
hot water tank keep the offices warm for half an hour. The compressor comes
last because production stops when the air pressure drops.

Rules:

1. When P_need > 0.1 kW, the first load in the order is shed that is running,
   answers on Modbus, draws at least PUseful_kW and has been on for at least
   its min on time.
2. When P_need <= 0.1 kW, the shed load with the highest order number comes back
   first, but only if its min off time has passed and the room below the
   target, P_target - Hyst_kW - P_pred (converted like P_need), is at least
   the power the load will draw. This gap of Hyst_kW stops loads from going
   on and off around the target.
3. A load whose max off time has passed comes back even if the limit is at
   risk. The heat pump and the compressor have limits because comfort and
   air pressure suffer. Another load is shed in the next step if needed.
   Max off restores also wait for StepDelay_s (one load per step, the most
   important first) and never come before the min off time.
4. If the air pressure falls below the minimum (pressure switch opens), the
   compressor comes back at once and is not shed while the pressure is low.
5. Min on and min off times apply in every mode, with rule 4 as the only
   exception, so that the manager does not switch a load too often. They count
   from the last switch by the PLC. The compressor and the heat pump also start
   and stop by their own controls; the PLC does not see or limit those starts.
6. A wallbox that was held at the dimmed level (section 7) counts as a
   partly shed load after the signal ends. It goes back to full current
   through rule 2, with P_back = 11 - 4.2 = 6.8 kW, one wallbox per step.

The 0.1 kW in rules 1 and 2 is a rounding band. The energy sum is a 32-bit
Real; at constant power exactly on the target its rounding alone gives a
P_need of up to 0.07 kW (checked for 5-400 kW). Without the band such noise
would shed a load at a power that is exactly on the target.

## 7. §14a EnWG dimming

Since 1 January 2024, new controllable consumers above 4.2 kW in the low
voltage grid (wallboxes, heat pumps, air conditioning, storage charging from
the grid) can be dimmed by the grid operator when the local grid is at risk
of overload. The operator may reduce the grid draw of each device to a
guaranteed minimum of 4.2 kW, not switch it off. Large heat pumps above 11 kW
have a higher minimum (connection power times a scaling factor, 0.4 at the
time of writing). With an energy management system (EMS), the operator sends
one combined minimum for all devices instead, and the EMS shares it out.
Source: Bundesnetzagentur, "Integration von steuerbaren
Verbrauchseinrichtungen" (checked December 2026).

This project uses the simple per-device case (direkte Steuerung). The control
box (Steuerbox) at the meter cabinet gives one relay contact.

- The contact goes through a coupling relay with two contacts. One contact
  goes directly to the heat pump's EVU input, set in the heat pump to "limit
  to 4.2 kW" (some models offer this, check the chosen model). The other
  goes to the PLC input DI_14aDim. The heat pump stays compliant even if the
  PLC is stopped.
- The PLC limits both wallboxes to 6 A per phase while the signal is on.
  At 230 V this is 3 x 230 V x 6 A = 4.14 kW, below 4.2 kW. At 240 V,
  which is still inside the normal voltage band, it is 4.32 kW. Whether 6 A
  is accepted must be checked against the grid operator's rules; if not,
  the wallbox has to be limited by power instead of current.
- Each wallbox is set at commissioning to fall back to 6 A if it gets no
  setpoint for 30 s, so a PLC or network failure also stays below 4.2 kW.
- The dimming applies in all modes, including Off and Manual.
- A device that cannot be set to exactly the reduced power has to go to the
  next lower value it can do (BK6-22-300, Anlage 1, no. 4.6). Above about
  233 V, 6 A is more than 4.2 kW, and the next lower value of these wallboxes
  is 0 A. This version does not measure the voltage and stays at 6 A.
- The peak-load logic keeps running. When it checks whether a shed §14a
  device may come back while dimming is on, it counts 4.2 kW instead of its
  nominal power.
- When the signal ends, the wallboxes do not jump back to 16 A together
  (+13.7 kW at once). In Auto they stay at 6 A and go back to 16 A one at a
  time, each only when there is room (section 6, rule 6). In Off and Manual
  they go back at once. The heat pump returns by itself, since its EVU input
  is wired directly.
- On some heat pumps, SG Ready contact 1 and the EVU input are the same
  terminal, and a setting in the heat pump decides whether it blocks or
  dims. Then the PLC's SG Ready contact and the control box contact meet at
  one input. Check the terminal plan of the chosen model before wiring.

The polarity of the control box contact (closed = dim or open = dim) is set
by the grid operator's technical connection rules (TAB). Here 1 = dim.

## 8. Modes

Mode is selected on the HMI ("LW_Data".Mode).

| Mode | Behaviour |
|------|-----------|
| Auto (1) | Peak-load management as in sections 5 and 6 |
| Manual (2) | Each load is shed or released by the operator on the HMI. Min on/off times still apply. |
| Off (0) | No peak-load management. Shed loads come back after their min off time. |

§14a dimming and the forced start of the compressor on low pressure apply in
all three modes. The max off times do not apply in Manual: a load the operator
sheds stays off until the operator releases it.

## 9. Faults and messages

| Code | Fault | Detection | Reaction |
|------|-------|-----------|----------|
| F01 | Grid meter does not answer | no good read for 5 s | Fallback: shed all loads in order (section 9.1) |
| F02 | Grid power implausible | below PMin_kW or above PMax_kW | Fallback |
| F03 | Grid meter frozen | energy counter unchanged for 10 s while P > 1 kW | Fallback |
| F04 | Sub-meter does not answer | no good read for 5 s | Heat pump and compressor counted at nominal power |
| F05 | Wallbox 1 not under control | no good read for 5 s, or the current in use (IR 3) differs from the setpoint for more than 5 s | Wallbox 1 left out of shedding. Without communication it uses its own 6 A fallback; setpoint writes to it are skipped until it answers again |
| F06 | Wallbox 2 not under control | same | same for wallbox 2 |
| F07 | Limit exceeded | a valid quarter hour closed above Limit_kW | Alarm stays until acknowledged |
| F08 | No reserve | P_need > 0 and no load left that may be shed | Warning while active |
| F09 | Air pressure low | pressure switch open | Compressor forced on (info) |
| F10 | PLC clock not set | system time year before 2025, or the clock cannot be read | Alarm; quarter hours would not match the meter. While the clock cannot be read, the second-by-second logic stands still: no load is shed or restored. Dimming and the forced start of the compressor still work, because they do not wait for the clock |
| M01 | §14a dimming active | DI_14aDim = 1 | Message, logged in seconds per interval |

F01-F07 and F10 switch the fault lamp on and open the collective fault relay
(Sammelstörmeldung). The relay is energised when there is no fault, so a
broken wire or a stopped PLC also shows as a fault at the building
management system.

### 9.1 Fallback when the grid power is unknown

Without a usable grid meter value the manager cannot tell how close the peak
is. It therefore sheds all sheddable loads in the normal order, one every
StepDelay_s, whether or not they draw power. Min on times, max off times and
the low-pressure rule still apply, so the compressor and heat pump still get
their run time. The last good power value is used for the interval energy,
and the interval is marked invalid in the log. When the meter is back, normal
restoring starts.

## 10. Logging

At the end of every quarter hour the PLC stores one record in a ring buffer
of 96 records (one day) in "LW_Data".Log:

- quarter hour index (0 = 00:00-00:15) and end time
- energy in kWh and average power in kW (over the seconds counted, see 10.1)
- highest 1-second power
- number of shed actions
- seconds with §14a dimming active
- valid flag: FALSE for the first, incomplete quarter hour after start-up, a
  meter fault, or a clock step of more than 10 s (the quarter hour in which
  it happens and the one it lands in)

### 10.1 Clock

The quarter hours follow the CPU's system time (UTC, RD_SYS_T), not local
time. Daylight saving changes therefore do not move the clock; German local
time differs from UTC by whole hours, so the boundaries are the same as the
meter's. Index 0 is 00:00-00:15 UTC. The end time in each record is local
time (RD_LOC_T) for reading on the HMI.

OB1 runs the logic once per change of the clock second, so each call stands
for one real second, whatever the clock says:

- Clock set back by up to 10 s (NTP correction): the logic stays at the
  latest time seen until the clock has caught up. Energy is still counted and
  no quarter hour is closed twice. The quarter hour then has up to 10 s more
  than 900 (or fewer, if the clock was set forward). The average is taken over
  the seconds counted, so it is still right and the record stays valid.
- Clock set by more than 10 s in either direction: the running quarter hour
  and the one the clock lands in are marked invalid, and counting starts again.
  The part of the quarter hour before the jump is taken at the present power
  for the prediction, so the manager does not see a half-empty interval. The same applies to the first quarter hour after start-up.
- After a step back of more than 10 s the same quarter hour index can occur
  twice in the log; the end time tells them apart.

Limit of this version: "LW_Data" is not retentive and holds one day, so a power
cycle clears the log and the parameters. For §14a the operator has to keep
proof of each dimming and show it on request for two years (BK6-22-300,
Anlage 1, no. 7). A real plant would write the records to a file or a database.

## 11. Out of scope

- Real hardware and wiring, cabinet layout, safety functions.
- The EMS variant of §14a and the EEBus interface of the control box.
- Stepwise wallbox control (for example 16 A, 10 A, 6 A, 0 A). Each wallbox
  is either on at full or dimmed current or paused.
- SG Ready state 3 (raised operation) to use cheap power.
- Price signals, PV surplus charging, battery storage.
- WinCC Unified screens (planned in docs/05-hmi.md). The operator panel that
  exists is the CODESYS one.
