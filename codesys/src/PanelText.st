PROGRAM PanelText
// Display texts for the native operator panel (OperatorPanel, built from
// panel.py). It only reads PLC_PRG and writes nothing back, so the peak load
// logic does not depend on it. MainTask calls it after PLC_PRG.
// Alarm texts and load states as in docs/05-hmi.md, sections 8 and 9.
VAR
    modeText : STRING(12);          // OFF, AUTO, MANUAL
    timeText : STRING(12);          // simulated time of day, hh:mm:ss
    alarmText : STRING(100);        // most important active alarm, 'No active alarm'
    nextText : STRING(120);         // what the operator does next
    limitText : STRING(20);         // BELOW LIMIT, ABOVE LIMIT
    lastAvg : REAL;                 // average of the last stored quarter hour
    validText : STRING(12);         // VALID, INVALID, none yet
    loadState : ARRAY[1..4] OF STRING(30);
    loadTime : ARRAY[1..4] OF STRING(16);
    dimText : STRING(12);           // state words of the switches
    pressText : STRING(12);
    meterText : STRING(12);
    freezeText : STRING(12);
    wb1Text : STRING(12);
    wb2Text : STRING(12);
    clockText : STRING(12);
    hideRed : BOOL;                 // red alarm line hidden unless an alarm (F01-F07, F10) is the most important
    hideYellow : BOOL;              // yellow line hidden unless the warning F08 is the most important
    hideAbove : BOOL;               // yellow ABOVE LIMIT hidden while the forecast is below the limit
    hideFallback : BOOL;            // meter fault text hidden while the grid meter value is good
    hideShedAll : BOOL;             // 'shed one by one' hidden unless AUTO works without a meter value
    hideNoComm : ARRAY[1..4] OF BOOL;
    hideAlarm : ARRAY[1..11] OF BOOL;   // alarm list: F01..F10, then M01
END_VAR
VAR_TEMP
    a : ARRAY[1..11] OF BOOL;
    k : INT;
    n : INT;
    top : INT;
    t : DINT;
    txt : STRING(30);
    last : INT;
END_VAR

// Implementation
CASE PLC_PRG.LW_Data.Mode OF
    1: modeText := 'AUTO';
    2: modeText := 'MANUAL';
ELSE
    modeText := 'OFF';
END_CASE;

t := PLC_PRG.secOfDay;
timeText := '';
FOR k := 1 TO 3 DO
    CASE k OF
        1: n := DINT_TO_INT(t / 3600);
        2: n := DINT_TO_INT((t / 60) MOD 60);
        3: n := DINT_TO_INT(t MOD 60);
    END_CASE;
    IF n < 10 THEN
        timeText := CONCAT(timeText, '0');
    END_IF;
    timeText := CONCAT(timeText, INT_TO_STRING(n));
    IF k < 3 THEN
        timeText := CONCAT(timeText, ':');
    END_IF;
END_FOR;

// Alarms, F01..F10 and M01
a[1] := PLC_PRG.LW_Data.Alarm.F01_MeterComm;
a[2] := PLC_PRG.LW_Data.Alarm.F02_MeterRange;
a[3] := PLC_PRG.LW_Data.Alarm.F03_MeterFrozen;
a[4] := PLC_PRG.LW_Data.Alarm.F04_SubComm;
a[5] := PLC_PRG.LW_Data.Alarm.F05_Wb1Comm;
a[6] := PLC_PRG.LW_Data.Alarm.F06_Wb2Comm;
a[7] := PLC_PRG.LW_Data.Alarm.F07_LimitExceeded;
a[8] := PLC_PRG.LW_Data.Alarm.F08_NoReserve;
a[9] := PLC_PRG.LW_Data.Alarm.F09_CompForcedOn;
a[10] := PLC_PRG.LW_Data.Alarm.F10_ClockNotSet;
a[11] := PLC_PRG.LW_Data.Alarm.M01_Dim14a;
n := 0;
FOR k := 1 TO 11 DO
    hideAlarm[k] := NOT a[k];
    IF a[k] THEN
        n := n + 1;
    END_IF;
END_FOR;
// Most important first: the alarms, then the warning F08, then F09 and M01.
IF a[1] THEN top := 1;
ELSIF a[2] THEN top := 2;
ELSIF a[3] THEN top := 3;
ELSIF a[10] THEN top := 10;
ELSIF a[7] THEN top := 7;
ELSIF a[4] THEN top := 4;
ELSIF a[5] THEN top := 5;
ELSIF a[6] THEN top := 6;
ELSIF a[8] THEN top := 8;
ELSIF a[9] THEN top := 9;
ELSIF a[11] THEN top := 11;
ELSE top := 0;
END_IF;
CASE top OF
    1: alarmText := 'F01 Grid meter does not answer';
    2: alarmText := 'F02 Grid power implausible';
    3: alarmText := 'F03 Grid meter frozen';
    4: alarmText := 'F04 Sub-meter does not answer';
    5: alarmText := 'F05 Wallbox 1 not under control';
    6: alarmText := 'F06 Wallbox 2 not under control';
    7: alarmText := 'F07 15-min limit exceeded';
    8: alarmText := 'F08 No reserve';
    9: alarmText := 'Info: F09 Compressor forced on';
    10: alarmText := 'F10 PLC clock not set';
    11: alarmText := 'Info: M01 $A714a dimming active';   // $A7 is the paragraph sign
ELSE
    alarmText := 'No active alarm';
END_CASE;
IF n > 1 THEN
    alarmText := CONCAT(alarmText, CONCAT(CONCAT(', and ', INT_TO_STRING(n - 1)), ' more in the list'));
END_IF;
hideRed := top = 0 OR top = 8 OR top = 9 OR top = 11;
hideYellow := top <> 8;

// What to do next: the most important alarm first, then the mode and the forecast.
CASE top OF
    1, 2, 3:
        nextText := 'Check the grid meter and the network.';
        IF PLC_PRG.LW_Data.Mode = 1 THEN
            nextText := CONCAT(nextText, ' Until then the loads are shed one by one.');
        END_IF;
    4:
        nextText := 'Check the sub-meter. Heat pump and compressor count at nominal power.';
    5:
        nextText := 'Check wallbox 1 and its Modbus settings. It is left out of shedding.';
    6:
        nextText := 'Check wallbox 2 and its Modbus settings. It is left out of shedding.';
    7:
        nextText := 'Read the log to find what ran, then press Acknowledge F07.';
    10:
        nextText := 'Set the PLC clock. Until then the quarter hours do not match the meter.';
    8:
        nextText := 'No load left to shed. Stop a large load by hand if the forecast stays above the limit.';
ELSE
    IF PLC_PRG.LW_Data.Mode = 2 THEN
        nextText := 'Mode MANUAL: loads are shed only by hand.';
    ELSIF PLC_PRG.LW_Data.Mode <> 1 THEN
        nextText := 'Mode OFF: the manager does not switch any load.';
    ELSIF PLC_PRG.IntervalFB.Pred_kW > PLC_PRG.ShedFB.Target_kW THEN
        nextText := 'Forecast above the target: the manager sheds loads. No action needed.';
    ELSE
        nextText := 'No action needed. The 15-min average stays below the limit.';
    END_IF;
END_CASE;

hideAbove := PLC_PRG.IntervalFB.Pred_kW <= PLC_PRG.LW_Data.Par.Limit_kW;
limitText := SEL(hideAbove, 'ABOVE LIMIT', 'BELOW LIMIT');
hideFallback := PLC_PRG.IntervalFB.MeterOk;
hideShedAll := hideFallback OR PLC_PRG.LW_Data.Mode <> 1;

last := (PLC_PRG.LW_Data.LogNext + 95) MOD 96;
lastAvg := PLC_PRG.LW_Data.Records[last].PAvg_kW;
IF PLC_PRG.LW_Data.Records[last].Valid THEN
    validText := 'VALID';
ELSIF PLC_PRG.LW_Data.Records[last].EndTime = T#0S THEN
    validText := 'none yet';
ELSE
    validText := 'INVALID';
END_IF;

// Load states, in this order (docs/05-hmi.md section 8)
FOR k := 1 TO 4 DO
    IF NOT PLC_PRG.LW_Data.Loads[k].Available THEN
        loadState[k] := 'NO CONTROL';
    ELSIF PLC_PRG.LW_Data.Loads[k].ForceOn THEN
        loadState[k] := 'FORCED ON (pressure low)';
    ELSIF PLC_PRG.LW_Data.Loads[k].Shed THEN
        loadState[k] := '[ ] SHED';
    ELSIF PLC_PRG.LW_Data.Loads[k].PlcDims AND (PLC_PRG.LW_Data.Loads[k].Limited OR PLC_PRG.DI_14aDim) THEN
        txt := CONCAT('[#] LIMITED ', INT_TO_STRING(PLC_PRG.LW_Data.Par.WbDim_A));
        loadState[k] := CONCAT(txt, ' A');
    ELSIF PLC_PRG.LW_Data.Loads[k].Limited THEN
        loadState[k] := '[#] LIMITED';
    ELSE
        loadState[k] := '[#] ON';
    END_IF;
    hideNoComm[k] := PLC_PRG.LW_Data.Loads[k].Available;
    t := PLC_PRG.LW_Data.Loads[k].TState_s;
    IF t >= 1000000 THEN
        loadTime[k] := '> 11 d';
    ELSE
        loadTime[k] := CONCAT(DINT_TO_STRING(t), ' s');
    END_IF;
END_FOR;

dimText := SEL(PLC_PRG.DI_14aDim, 'off', 'ON');
pressText := SEL(PLC_PRG.DI_CompPressOk, 'LOW', 'OK');
meterText := SEL(PLC_PRG.Meters.MeterFault, 'off', 'ON');
freezeText := SEL(PLC_PRG.FreezeMeter, 'off', 'ON');
wb1Text := SEL(PLC_PRG.Meters.Wb1Fault, 'off', 'ON');
wb2Text := SEL(PLC_PRG.Meters.Wb2Fault, 'off', 'ON');
clockText := SEL(PLC_PRG.PauseClock, 'running', 'PAUSED');
