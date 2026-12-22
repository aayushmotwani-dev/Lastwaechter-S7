PROGRAM PLC_PRG
VAR
LW_Data : ST_LW_Data;
    DI_14aDim : BOOL;
    DI_BtnAck : BOOL;
    DI_CompPressOk : BOOL;
    DQ_AlarmRelay : BOOL;
    DQ_CompBlock : BOOL;
    DQ_HpSG1 : BOOL;
    DQ_HpSG2 : BOOL;
    DQ_LampDim : BOOL;
    DQ_LampFault : BOOL;
    DQ_LampShed : BOOL;
    IntervalFB : LW_Interval;
    ShedFB : LW_Shed;
    Meters : ST_Meters;
    initialized, PauseClock, ManualMeter, FreezeMeter, StepOnce : BOOL;
    Base_kW : REAL := 87.0;
    tick : TON;
    wh : LREAL;
    Period : TIME := T#100MS;
    // fault injection for the parts the Siemens version reads from hardware
    Wb1Stuck, Wb2Stuck : BOOL;     // wallbox keeps its old current limit
    MeterNaN : BOOL;               // grid meter delivers NaN
    ClockFail : BOOL;              // reading the clock fails
    SimYear : INT := 2026;         // example year of the simulated clock
    nanBits : DWORD := 16#7FC00000;
    pReal : POINTER TO REAL;
    TDiffWb1 : TON;
    TDiffWb2 : TON;
    wb1Fault : BOOL;
    wb2Fault : BOOL;
    clockOk : Bool;
      secOfDay : DInt;
      i : Int;
      closedOver : Bool;
      anyShed : Bool;
      anyFault : Bool;
      wb1A : Int;
      wb2A : Int;
      outWord : Word;
   END_VAR

// Implementation

// Each pulse is one simulated second. No fieldbus or physical outputs.
IF NOT initialized THEN
    LW_Data.Loads[1].Name := 'Wallbox 2';
    LW_Data.Loads[1].PNom_kW := 11.0;
    LW_Data.Loads[1].MinOn_s := 120;
    LW_Data.Loads[1].MinOff_s := 60;
    LW_Data.Loads[1].MaxOff_s := 0;
    LW_Data.Loads[1].Is14a := TRUE;
    LW_Data.Loads[1].PlcDims := TRUE;
    LW_Data.Loads[2].Name := 'Wallbox 1';
    LW_Data.Loads[2].PNom_kW := 11.0;
    LW_Data.Loads[2].MinOn_s := 120;
    LW_Data.Loads[2].MinOff_s := 60;
    LW_Data.Loads[2].MaxOff_s := 0;
    LW_Data.Loads[2].Is14a := TRUE;
    LW_Data.Loads[2].PlcDims := TRUE;
    LW_Data.Loads[3].Name := 'Heat pump';
    LW_Data.Loads[3].PNom_kW := 9.0;
    LW_Data.Loads[3].MinOn_s := 600;
    LW_Data.Loads[3].MinOff_s := 300;
    LW_Data.Loads[3].MaxOff_s := 1800;
    LW_Data.Loads[3].Is14a := TRUE;
    LW_Data.Loads[3].PlcDims := FALSE;
    LW_Data.Loads[4].Name := 'Compressor';
    LW_Data.Loads[4].PNom_kW := 22.0;
    LW_Data.Loads[4].MinOn_s := 300;
    LW_Data.Loads[4].MinOff_s := 60;
    LW_Data.Loads[4].MaxOff_s := 600;
    LW_Data.Loads[4].Is14a := FALSE;
    LW_Data.Loads[4].PlcDims := FALSE;

    DI_CompPressOk := TRUE;
    initialized := TRUE;
END_IF;
tick(IN := NOT tick.Q AND NOT PauseClock, PT := Period);
IF tick.Q OR StepOnce THEN
    StepOnce := FALSE;
    secOfDay := (secOfDay + 1) MOD 86400;
    IF NOT ManualMeter THEN
        Meters.Wb1P_kW := INT_TO_REAL(LW_Data.Wb1Set_A) * 0.6875;
        Meters.Wb2P_kW := INT_TO_REAL(LW_Data.Wb2Set_A) * 0.6875;
        Meters.HpP_kW := SEL(DQ_HpSG1,9.0,0.0);
        Meters.CompP_kW := SEL(DQ_CompBlock,22.0,0.0);
        Meters.GridP_kW := Base_kW + Meters.Wb1P_kW + Meters.Wb2P_kW + Meters.HpP_kW + Meters.CompP_kW;
        IF NOT FreezeMeter THEN
            wh := wh + REAL_TO_LREAL(MAX(0.0,Meters.GridP_kW)) / 3.6;
            Meters.GridE_Wh := LREAL_TO_UDINT(wh);
        END_IF;
    END_IF;
END_IF;
IF MeterNaN THEN
    pReal := ADR(nanBits);
    Meters.GridP_kW := pReal^;
END_IF;
// Simulated wallboxes report the current limit they use.
IF NOT Wb1Stuck THEN
    Meters.Wb1InUse_A := LW_Data.Wb1Set_A;
END_IF;
IF NOT Wb2Stuck THEN
    Meters.Wb2InUse_A := LW_Data.Wb2Set_A;
END_IF;
// As in LW_Modbus: a wallbox that answers but does not take over the setpoint
// for 5 s is not under control.
TDiffWb1(IN := Meters.Wb1InUse_A <> LW_Data.Wb1Set_A, PT := T#5S);
TDiffWb2(IN := Meters.Wb2InUse_A <> LW_Data.Wb2Set_A, PT := T#5S);
wb1Fault := Meters.Wb1Fault OR TDiffWb1.Q;
wb2Fault := Meters.Wb2Fault OR TDiffWb2.Q;
// shed order: 1 wallbox 2, 2 wallbox 1, 3 heat pump, 4 compressor
	    LW_Data.Loads[1].PAct_kW := Meters.Wb2P_kW;
	    LW_Data.Loads[1].Available := NOT wb2Fault;
	    LW_Data.Loads[2].PAct_kW := Meters.Wb1P_kW;
	    LW_Data.Loads[2].Available := NOT wb1Fault;
	    IF Meters.SubFault THEN
	        // sub-meter silent: assume both loads draw their nominal power
	        LW_Data.Loads[3].PAct_kW := LW_Data.Loads[3].PNom_kW;
	        LW_Data.Loads[4].PAct_kW := LW_Data.Loads[4].PNom_kW;
	    ELSE
	        LW_Data.Loads[3].PAct_kW := Meters.HpP_kW;
	        LW_Data.Loads[4].PAct_kW := Meters.CompP_kW;
	    END_IF;
	    // pressure switch is closed while the air pressure is above the minimum
	    LW_Data.Loads[4].ForceOn := NOT DI_CompPressOk;


	// Once per clock second: interval, prediction, shedding
	    // secOfDay stands in for RD_SYS_T (UTC). ClockFail stands in for a
	    // negative RD_SYS_T return value: then skip this cycle.
	    clockOk := NOT ClockFail;
	    closedOver := FALSE;
	    IF clockOk AND secOfDay <> LW_Data.LastTod THEN
	        LW_Data.LastTod := secOfDay;
	        IntervalFB(Tod_s := secOfDay,
	                         P_kW := Meters.GridP_kW,
	                         Energy_Wh := Meters.GridE_Wh,
	                         CommFault := Meters.MeterFault,
	                         Dim14a := DI_14aDim,
	                         ShedCount := ShedFB.ShedCount,
	                         Par := LW_Data.Par);
	        ShedFB(Pred_kW := IntervalFB.Pred_kW,
	                     Elapsed_s := IntervalFB.Elapsed_s,
	                     MeterOk := IntervalFB.MeterOk,
	                     Mode := LW_Data.Mode,
	                     Dim14a := DI_14aDim,
	                     Dt_s := IntervalFB.Dt_s,
	                     Par := LW_Data.Par,
	                     Loads := LW_Data.Loads);
	        IF IntervalFB.NewRecord THEN
	            LW_Data.Records[LW_Data.LogNext] := IntervalFB.Record;
	            LW_Data.Records[LW_Data.LogNext].EndTime := DINT_TO_TIME(secOfDay * 1000);
	            LW_Data.LogNext := (LW_Data.LogNext + 1) MOD 96;
	            closedOver := IntervalFB.Record.Valid
	                           AND IntervalFB.Record.PAvg_kW > LW_Data.Par.Limit_kW;
	        END_IF;
	    END_IF;


	// Alarms
	    LW_Data.Alarm.F01_MeterComm := IntervalFB.Fault = 1;
	    LW_Data.Alarm.F02_MeterRange := IntervalFB.Fault = 2;
	    LW_Data.Alarm.F03_MeterFrozen := IntervalFB.Fault = 3;
	    LW_Data.Alarm.F04_SubComm := Meters.SubFault;
	    LW_Data.Alarm.F05_Wb1Comm := wb1Fault;
	    LW_Data.Alarm.F06_Wb2Comm := wb2Fault;
	    LW_Data.Alarm.F07_LimitExceeded := closedOver
	        OR (LW_Data.Alarm.F07_LimitExceeded AND NOT DI_BtnAck);
	    LW_Data.Alarm.F08_NoReserve := ShedFB.NoReserve;
	    LW_Data.Alarm.F09_CompForcedOn := LW_Data.Loads[4].ForceOn;
	    LW_Data.Alarm.F10_ClockNotSet := NOT clockOk OR SimYear < 2025;
	    LW_Data.Alarm.M01_Dim14a := DI_14aDim;

	    anyFault := LW_Data.Alarm.F01_MeterComm OR LW_Data.Alarm.F02_MeterRange
	        OR LW_Data.Alarm.F03_MeterFrozen OR LW_Data.Alarm.F04_SubComm
	        OR LW_Data.Alarm.F05_Wb1Comm OR LW_Data.Alarm.F06_Wb2Comm
	        OR LW_Data.Alarm.F07_LimitExceeded OR LW_Data.Alarm.F10_ClockNotSet;


	// Outputs
	    // §14a dimming applies in every mode
	    IF LW_Data.Loads[2].Shed THEN
	        wb1A := 0;
	    ELSIF DI_14aDim OR LW_Data.Loads[2].Limited THEN
	        wb1A := MIN(LW_Data.Par.WbMax_A, LW_Data.Par.WbDim_A);
	    ELSE
	        wb1A := LW_Data.Par.WbMax_A;
	    END_IF;
	    IF LW_Data.Loads[1].Shed THEN
	        wb2A := 0;
	    ELSIF DI_14aDim OR LW_Data.Loads[1].Limited THEN
	        wb2A := MIN(LW_Data.Par.WbMax_A, LW_Data.Par.WbDim_A);
	    ELSE
	        wb2A := LW_Data.Par.WbMax_A;
	    END_IF;
	    LW_Data.Wb1Set_A := wb1A;
	    LW_Data.Wb2Set_A := wb2A;

	    DQ_HpSG1 := LW_Data.Loads[3].Shed;   // SG Ready state 1 (1:0) = blocked
	    DQ_HpSG2 := FALSE;   // state 2 (0:0) = normal operation
	    DQ_CompBlock := LW_Data.Loads[4].Shed;

	    anyShed := FALSE;
	    FOR i := 1 TO 4 DO
	        anyShed := anyShed OR LW_Data.Loads[i].Shed;
	    END_FOR;
	    DQ_LampDim := DI_14aDim;
	    DQ_LampShed := anyShed;
	    DQ_LampFault := anyFault;
	    // energised = no fault, so a wire break or a stopped PLC also reports a fault
	    DQ_AlarmRelay := NOT anyFault;

	    // simulation only: the relay states the Python plant model needs to see
	    outWord := 16#0000;
	    IF DQ_CompBlock THEN
	        outWord := outWord OR 16#0001;
	    END_IF;
	    IF DQ_HpSG1 THEN
	        outWord := outWord OR 16#0002;
	    END_IF;
	    IF DQ_HpSG2 THEN
	        outWord := outWord OR 16#0004;
	    END_IF;
	    IF DI_14aDim THEN
	        outWord := outWord OR 16#0008;
	    END_IF;
	    LW_Data.SimOutWord := outWord;
