# Lastwaechter S7: HMI screens

Version 0.1, December 2026. The planned screens for WinCC Unified, not built
yet. The panel that exists is the CODESYS one, see codesys/README.md.

The rules follow ISA-101: grey screens, colour only for abnormal states, every state also as
text, the same names as in the code. The control names used below (Trend
control, Alarm control, I/O field, Symbolic I/O field, Bar) are taken from
the WinCC Unified documentation of earlier versions and are to be confirmed
in V21.

Layout size: 1280 x 800 pixels (example; it fits a 10" panel and a PC window).

## 1. Frame

Every screen has the same frame. Only the work area changes.

| Part | Height | Content | Tags |
|------|--------|---------|------|
| Header | 48 px | "Lastwaechter S7", mode as text (OFF / AUTO / MANUAL), local date and time, logged-in user | "LW_Data".Mode (Symbolic I/O field, text list 0 OFF, 1 AUTO, 2 MANUAL) |
| Alarm line | 32 px | newest active alarm: code, text, time; empty grey bar when none | Alarm control, one line |
| Work area | 640 px | the screen | see below |
| Navigation bar | 80 px | Overview, Loads, Log, Modbus, Alarms, Parameters (lock symbol) | screen changes |

The mode is shown in the header on every screen, because the same picture
means something different in OFF (manager not acting) and AUTO.

## 2. Screen levels

| Level | Screen | Purpose | Login |
|-------|--------|---------|-------|
| 1 | Overview | Is the quarter hour going to stay below the limit, and what is the manager doing about it? | none |
| 2 | Loads | State, power and timers of the four loads | none |
| 2 | Log | The last 96 quarter hours | none |
| 3 | Modbus | Communication state of the four devices | none |
| - | Alarms | Active alarms and history | none; acknowledging needs role Operator |
| 4 | Parameters | Limits, mode, manual commands | role Engineer |

Viewing needs no login. Anything that changes the plant (mode, manual shed,
parameters) is on level 4 behind the Engineer role and asks for a confirm.

## 3. Overview (level 1)

    +------------------------------------------------------------------------------+
    | Lastwaechter S7                 AUTO            20.12.2026 08:07:41   (none) |
    +------------------------------------------------------------------------------+
    | no active alarm                                                              |
    +------------------------------------------------------------------------------+
    | 15-MIN AVERAGE, FORECAST             | RUNNING QUARTER HOUR                  |
    | 150.5 kW                             | [##########----------]   461 / 900 s  |
    | target 145.0 kW    limit 150.0 kW    | energy so far              17.99 kWh  |
    | [########################|##|>  ]    | grid power now             161.0 kW   |
    | 0                  target limit 200  | power to take off           11.3 kW   |
    |                                      | last quarter hour   138.6 kW  VALID   |
    |------------------------------------------------------------------------------|
    | kW                                                                           |
    | 200 +                                                                        |
    |     |                                        ......  grid power (1 s)        |
    | 150 +----------------------------------------------- limit                   |
    | 145 +- - - - - - - - - - - - - - - - - - - - - - - - target                  |
    |     |  ___________________________________/   forecast (15-min average)      |
    | 100 +                                                                        |
    |     +--------+--------+--------+--------+--------+                           |
    |   07:40    07:45    07:50    07:55    08:00    08:05   (30 min of 1 s values)|
    |------------------------------------------------------------------------------|
    | WALLBOX 2      | WALLBOX 1      | HEAT PUMP      | COMPRESSOR     | 14a      |
    | [ ] SHED       | [ ] SHED       | [#] ON         | [#] ON         | not      |
    | 0.0 kW         | 0.0 kW         | 9.0 kW         | 22.0 kW        | active   |
    | for 10 s       | for 0 s        | for 2410 s     | for 960 s      |          |
    +------------------------------------------------------------------------------+
    | Overview | Loads | Log | Modbus | Alarms | Parameters (locked)               |
    +------------------------------------------------------------------------------+

The numbers are those of the worked example in docs/03-algorithm.md at 461 s:
the forecast is above the limit, so the bar end past the limit mark is drawn
in yellow with the text "ABOVE LIMIT", and the manager has just shed the
second wallbox.

| Element | Control | Tag | Format |
|---------|---------|-----|--------|
| Forecast | I/O field, output, 32 px | "LW_Interval_DB".Pred_kW | 0.0 kW |
| Target, limit | I/O field, output | "LW_Shed_DB".Target_kW, "LW_Data".Par.Limit_kW | 0.0 kW |
| Forecast bar | Bar, 0-200 kW, marks at target and limit; yellow plus "ABOVE LIMIT" past the limit | "LW_Interval_DB".Pred_kW | |
| Progress | Bar 0-900 s plus number | "LW_Interval_DB".Elapsed_s | 0 s |
| Energy so far | I/O field | "LW_Interval_DB".Energy_kWh | 0.00 kWh |
| Grid power | I/O field | "LW_Modbus_DB".GridP_kW | 0.0 kW |
| Power to take off | I/O field | "LW_Shed_DB".Need_kW; negative means room, 9999.0 means fallback (F01-F03) | 0.0 kW |
| Last quarter hour | I/O field plus text | "LW_Interval_DB".Record.PAvg_kW, Record.Valid (VALID / INVALID) | 0.0 kW |
| Trend | Trend control, 30 min, 1 s | GridP_kW (thin dark grey), Pred_kW (thick black), Limit_kW (solid line), Target_kW (dashed) | 0-200 kW |
| Load tile 1-4 | group: Symbolic I/O field + I/O fields | "LW_Data".Loads[1..4].Shed, Limited, ForceOn, Available, PAct_kW, TState_s | see section 8 |
| §14a tile | Symbolic I/O field | "DI_14aDim" | not active / DIMMING M01 |

The trend shows the forecast, not the 1-s power, as the main line: a short
spike above 150 kW is not a problem, a forecast above 150 kW is. The grid
power stays in the trend as a thin line so the operator can see why the
forecast moves.

The text in brackets in the load tiles is a symbol: a filled square for a
load that runs, an empty square for a shed load. Shed is a normal state of
the manager, so it is drawn in grey, not in a warning colour. The Unity twin
differs here: its alarm list repeats the cabinet lamp "load shed" in yellow.

## 4. Loads (level 2)

One row per load, in shed order.

| Column | Tag | Format |
|--------|-----|--------|
| Order, name | "LW_Data".Loads[i].Name | text |
| State | Shed, Limited, ForceOn, Available | text, section 8 |
| Power now / nominal | PAct_kW / PNom_kW | 0.0 kW |
| Time in state | TState_s | 0 s; "> 11 d" when 1000000 |
| Min on / min off / max off | MinOn_s, MinOff_s, MaxOff_s | 0 s; max off 0 shown as "none" |
| §14a device | Is14a | yes / no |
| Wallbox current set / in use | "LW_Data".Wb1Set_A, Wb2Set_A, "LW_Modbus_DB".Wb1InUse_A, Wb2InUse_A | 0 A |

Next to the table: shed actions since start ("LW_Shed_DB".ShedCount) and the
air pressure switch ("DI_CompPressOk": OK / LOW).

## 5. Log (level 2)

A list of the 96 records in "LW_Data".Log, newest first (the newest is at
index LogNext - 1, MOD 96). Columns: Index, EndTime (local), PAvg_kW (0.0),
PMax_kW (0.0), Energy_kWh (0.00), ShedEvents, Dim_s, Valid (VALID / INVALID).
A record above Limit_kW is marked with the text "OVER" and a red cell, since
it costs money for the whole year.

How the list is built (one screen window per row, or a script that reads the
array) is decided in the trial. Export to CSV is a later step (spec
section 10).

## 6. Modbus (level 3)

| Element | Tag | Format |
|---------|-----|--------|
| State per device: meter, sub-meter, wallbox 1, wallbox 2 | "LW_Modbus_DB".MeterFault, SubFault, Wb1Fault, Wb2Fault | OK / NO COMM (F01, F04, F05, F06) |
| Meter check | "LW_Interval_DB".Fault | text list: 0 OK, 1 NO ANSWER F01, 2 OUT OF RANGE F02, 3 FROZEN F03 |
| Values read | GridP_kW, GridE_Wh, HpP_kW, CompP_kW, Wb1P_kW, Wb2P_kW | 0.0 kW, 0 Wh |
| Current slot | "LW_Modbus_DB".Slot | 1-12 |
| Failed requests | "LW_Modbus_DB".ErrorCount | 0 |
| Last error | "LW_Modbus_DB".LastStatus | hex, 16#0000, with a note to look it up in the MB_CLIENT help |
| Connections | "LW_Comm".Conn[1..4].RemoteAddress.ADDR and RemotePort | 192.168.0.10:5020 |

This screen is for commissioning and fault finding, so it shows raw values.

## 7. Parameters and manual commands (level 4, role Engineer)

| Element | Tag | Input range | Note |
|---------|-----|-------------|------|
| Mode | "LW_Data".Mode | 0, 1, 2 (three buttons) | "Set AUTO", "Set OFF", "Set MANUAL", each with a confirm |
| Peak limit | Par.Limit_kW | 50-400 kW | |
| Margin | Par.Margin_kW | 0-20 kW | |
| Hysteresis | Par.Hyst_kW | 0-30 kW | |
| Step delay | Par.StepDelay_s | 1-60 s | |
| Minimum remaining time | Par.TRemMin_s | 30-300 s | |
| Useful power | Par.PUseful_kW | 0-5 kW | |
| Grid power range | Par.PMin_kW, Par.PMax_kW | -500-0 kW, 100-1000 kW | PMin below minus the PV peak power, if there is PV |
| Frozen time | Par.Frozen_s | 5-60 s | |
| §14a values | Par.Dim_kW, Par.WbMax_A, Par.WbDim_A | read only | set by law and by the wallbox; changed only in the program |
| Manual shed | "LW_Data".Loads[1..4].ManualShed | on/off per load | only in MANUAL; buttons "Shed wallbox 2", "Release wallbox 2", ...; min on/off times still apply |

The input ranges are example values and are only checked by the HMI. The PLC
does not check them again; a Mode other than 0-2 is treated like OFF.

## 8. Load states as text

One text per state, decided in this order:

| Condition | Text | Colour |
|-----------|------|--------|
| NOT Available | NO CONTROL | red, white text |
| ForceOn | FORCED ON (pressure low) | cyan |
| Shed | SHED | grey, empty square |
| Limited or "DI_14aDim" (wallboxes) | LIMITED 6 A | grey |
| else | ON | grey, filled square |

## 9. Alarms

The alarms are triggered by the Bool members of "LW_Data".Alarm. If Unified
needs an integer trigger tag with a bit number, the bits are packed into a
Word in OB1 (to check in the trial).

| Code | Class | Alarm text | Cause | What to do |
|------|-------|------------|-------|------------|
| F01 | Alarm | Grid meter does not answer | no good Modbus read for 5 s: cable, IP address, meter power supply | Check the meter and the network. In AUTO all loads are shed one by one until it answers. |
| F02 | Alarm | Grid power implausible | meter value below PMin_kW or above PMax_kW | Check the meter's register map and scaling; with PV, check PMin_kW. Fallback as F01. |
| F03 | Alarm | Grid meter frozen | energy counter unchanged for 10 s while more than 1 kW flows | Check the meter; it may answer with old values. Fallback as F01. |
| F04 | Alarm | Sub-meter does not answer | no good read for 5 s | Check the sub-meter. Heat pump and compressor are counted at nominal power. |
| F05 | Alarm | Wallbox 1 not under control | no answer for 5 s, or current in use differs from the setpoint for 5 s | Check the wallbox and its Modbus settings. It is left out of shedding; without communication it falls back to 6 A. |
| F06 | Alarm | Wallbox 2 not under control | as F05 | as F05 |
| F07 | Alarm | 15-min limit exceeded | a valid quarter hour closed above Limit_kW | Read the Log, find what ran. Acknowledge with the button I0.2 (DI_BtnAck); the PLC keeps F07 until then. |
| F08 | Warning | No reserve | forecast above target and no load left that may be shed | Nothing to switch automatically. Stop a large load by hand if the forecast stays above the limit. |
| F09 | Info | Compressor forced on | air pressure switch open | None; the compressor runs until the pressure is back. |
| F10 | Alarm | PLC clock not set | system time year before 2025, or reading the clock failed | Set the CPU time (NTP). Until then quarter hours do not match the meter. |
| M01 | Message | §14a dimming active | grid operator's control box signal on | None. Wallboxes at 6 A, heat pump limited by its own input. |

Alarm list: active alarms first, newest on top, with a column "Ack" showing
"not acknowledged" and an open-circle symbol, or "acknowledged" and a filled
circle. History on a second tab. Acknowledging in the HMI does not reset the
F07 latch in the PLC; an HMI reset tag is not part of this version.

## 10. Colour and text rules

| Use | Colour | Text on it | Contrast |
|-----|--------|-----------|----------|
| Screen background | #DCDCDC | #1A1A1A | 12.7:1 |
| Value fields | #F0F0F0 | #1A1A1A | 15.3:1 |
| Secondary text (units, labels) | #DCDCDC | #5A5A5A | 5.0:1 |
| Header and navigation bar | #3C3C3C | #FFFFFF | 11.0:1 |
| Alarm (red) | #C00000 | #FFFFFF | 6.5:1 |
| Warning (yellow) | #FFD200 | #1A1A1A | 12.0:1 |
| Info and message (cyan) | #4FC3F7 | #1A1A1A | 8.7:1 |
| Inactive or disabled | #B4B4B4 | #1A1A1A | 8.4:1 |

All pairs are above 4.5:1, the WCAG AA value for normal text (ratios
calculated with the WCAG formula). Red, yellow and cyan are used for nothing
else. Normal running is grey and white, never green.

Text:

- Labels in capitals only for states (ON, SHED, NO CONTROL); everything else in
  sentence case.
- Values right-aligned with the unit after a space: "141.3 kW". Power with
  one decimal, energy with two, current and seconds without decimals.
- Minimum text size 14 px; the forecast 32 px.
- Every coloured state also has a word, and the load tiles a symbol, so the
  screen can be read in grey scale and by colour-blind operators.
- Names as in the code and the I/O list: "Wallbox 2", not "WB2" or "EV
  charger 2"; fault codes F01-F10 everywhere.
- Buttons say what they do: "Set AUTO", "Shed heat pump", "Release heat
  pump". Every button that changes the plant asks "Set mode to AUTO? Yes /
  No".
