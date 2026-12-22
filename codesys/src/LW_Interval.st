FUNCTION_BLOCK LW_Interval
// Meter check, energy of the running quarter hour and its predicted average.
// Call once per clock second. Reference: sim/peak.py, interval_step().
   VAR_INPUT
      Tod_s : DInt;   // UTC time of day in seconds, 0..86399 (no daylight saving steps)
      P_kW : Real;   // grid power from the meter
      Energy_Wh : UDInt;   // grid meter energy counter
      CommFault : Bool;   // meter does not answer
      Dim14a : Bool;   // control box signal active
      ShedCount : DInt;   // running total from LW_Shed
      Par : LW_typeParams;
   END_VAR

   VAR_OUTPUT
      Dt_s : DInt;
      Elapsed_s : DInt;
      Pred_kW : Real;
      Fault : Int;   // 0 ok, 1 no answer, 2 out of range, 3 frozen
      MeterOk : Bool;
      NewRecord : Bool;   // TRUE for one call when an interval has closed
      Record : LW_typeRecord;
   END_VAR

   VAR
      PrevTod : DInt := -1;
      Index : DInt := -1;
      Energy_kWh : Real;
      PMax_kW : Real;
      ShedAtStart : DInt;
      Dim_s : DInt;
      Valid : Bool;
      PLast_kW : Real;
      EPrev_Wh : UDInt;
      ESame_s : DInt;
      DimPrev : Bool;
      Missing_s : DInt;   // seconds of the running interval before it was observed
   END_VAR

   VAR_TEMP
      secOfDay : DInt;
      first : Bool;
      clockStep : DInt;
      hold : Bool;
      jump : Bool;
      p : Real;
      idx : DInt;
      tRem : DInt;
   END_VAR

// Implementation
// Clock
	    // OB1 calls this once per change of the clock second, so one real
	    // second has passed since the last call, whatever the clock now says.
	    secOfDay := Tod_s;
	    first := PrevTod < 0;
	    IF first THEN
	        clockStep := 0;
	    ELSE
	        clockStep := (secOfDay - PrevTod + 86400) MOD 86400;
	    END_IF;
	    // set back by up to 10 s (or not moved): stay at the latest time seen until
	    // the clock has caught up, so no quarter hour is closed twice
	    hold := NOT first AND (clockStep = 0 OR clockStep >= 86400 - 10);
	    // set by more than 10 s either way: the running interval is no longer complete
	    jump := NOT first AND clockStep > 10 AND clockStep < 86400 - 10;
	    IF hold THEN
	        secOfDay := PrevTod;
	    END_IF;
	    PrevTod := secOfDay;
	    Dt_s := 1;


	// Meter value check
	    // A working meter's counter rises at least 1 Wh every 3.6 s above 1 kW.
	    IF Energy_Wh = EPrev_Wh AND P_kW > 1.0 THEN
	        ESame_s := ESame_s + Dt_s;
	    ELSE
	        ESame_s := 0;
	    END_IF;
	    EPrev_Wh := Energy_Wh;
	    IF CommFault THEN
	        Fault := 1;
	    ELSIF NOT (P_kW >= Par.PMin_kW AND P_kW <= Par.PMax_kW) THEN   // also catches NaN
	        Fault := 2;
	    ELSIF ESame_s >= Par.Frozen_s THEN
	        Fault := 3;
	    ELSE
	        Fault := 0;
	    END_IF;
	    MeterOk := Fault = 0;
	    IF MeterOk THEN
	        PLast_kW := P_kW;
	    END_IF;
	    p := PLast_kW;


	// Integrate the last second into the running interval
	    IF Index >= 0 THEN
	        Energy_kWh := Energy_kWh + p * DINT_TO_REAL(Dt_s) / 3600.0;
	        PMax_kW := MAX(PMax_kW, p);
	        IF DimPrev THEN   // the signal as it was during that second
	            Dim_s := Dim_s + Dt_s;
	        END_IF;
	        IF Fault <> 0 OR jump THEN
	            Valid := FALSE;
	        END_IF;
	    END_IF;
	    DimPrev := Dim14a;


	// Interval change on the clock quarter hour
	    NewRecord := FALSE;
	    idx := secOfDay / 900;
	    IF idx <> Index THEN
	        IF Index >= 0 THEN
	            Record.Index := DINT_TO_INT(Index);
	            Record.Energy_kWh := Energy_kWh;
	            Record.PAvg_kW := Energy_kWh / 0.25;
	            Record.PMax_kW := PMax_kW;
	            Record.ShedEvents := ShedCount - ShedAtStart;
	            Record.Dim_s := Dim_s;
	            Record.Valid := Valid;
	            NewRecord := TRUE;
	        END_IF;
	        // complete unless this is the first interval after start-up or the
	        // clock jumped into it (steps of up to 10 s cross one boundary at most)
	        Valid := Index >= 0 AND NOT jump;
	        // the part before the first call is counted at the present power
	        Missing_s := secOfDay MOD 900;
	        Index := idx;
	        Energy_kWh := 0.0;
	        PMax_kW := 0.0;
	        ShedAtStart := ShedCount;
	        Dim_s := 0;
	    END_IF;


	// Prediction of the interval average
	    Elapsed_s := secOfDay MOD 900;
	    tRem := 900 - Elapsed_s;
	    Pred_kW := (Energy_kWh + p * DINT_TO_REAL(tRem + Missing_s) / 3600.0) / 0.25;
