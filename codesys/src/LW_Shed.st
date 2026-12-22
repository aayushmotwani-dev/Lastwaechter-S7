FUNCTION_BLOCK LW_Shed
// Sheds or restores at most one load per StepDelay_s. Loads[1..4] are in shed
// order. Call once per clock second, after LW_Interval.
// Reference: sim/peak.py, shed_step().
   VAR_INPUT
      Pred_kW : Real;
      Elapsed_s : DInt;
      MeterOk : Bool;
      Mode : Int;   // 0 Off, 1 Auto, 2 Manual
      Dim14a : Bool;
      Dt_s : DInt;
      Par : LW_typeParams;
   END_VAR

   VAR_OUTPUT
      Need_kW : Real;   // power to take off now
      Target_kW : Real;   // Limit_kW - Margin_kW, for the HMI
      NoReserve : Bool;   // Need_kW > 0 and no load left that may be shed
      ShedCount : DInt;   // running total of shed actions
   END_VAR

   VAR_IN_OUT
      Loads : Array[1..4] of LW_typeLoad;
   END_VAR

   VAR
      TAction_s : DInt := 1000000;   // seconds since the last switching action
   END_VAR

   VAR_TEMP
      i : Int;
      cand : Int;
      want : Bool;
      tRem : DInt;
      target : Real;
      pBack : Real;
      headroom : Real;
   END_VAR

   VAR CONSTANT
      N_LOADS : Int := 4;
      BIG_S : DInt := 1000000;
      NEED_BLIND_KW : Real := 9999.0;
      NEED_EPS_KW : Real := 0.1;   // Real rounding of the energy sum gives up to 0.07 kW of need at constant power on the target
      MODE_AUTO : Int := 1;
      MODE_MANUAL : Int := 2;
   END_VAR

// Implementation
// Timers
	    TAction_s := MIN(TAction_s + Dt_s, BIG_S);
	    FOR i := 1 TO N_LOADS DO
	        Loads[i].TState_s := MIN(Loads[i].TState_s + Dt_s, BIG_S);
	    END_FOR;
	    NoReserve := FALSE;
	    Need_kW := 0.0;
	    target := Par.Limit_kW - Par.Margin_kW;
	    Target_kW := target;


	// §14a: hold the loads the PLC dims itself
	    // After the signal ends, Auto releases them one at a time below;
	    // Off and Manual release them at once.
	    FOR i := 1 TO N_LOADS DO
	        IF Dim14a AND Loads[i].PlcDims THEN
	            Loads[i].Limited := TRUE;
	        ELSIF Mode <> MODE_AUTO THEN
	            Loads[i].Limited := FALSE;
	        END_IF;
	    END_FOR;

	
	// Process demand comes first in every mode
	    FOR i := 1 TO N_LOADS DO
	        IF Loads[i].ForceOn AND Loads[i].Shed THEN
	            Loads[i].Shed := FALSE;
	            Loads[i].TState_s := 0;
	            TAction_s := 0;
	        END_IF;
	    END_FOR;


	// Off and Manual
	    // follow the command; min on/off times still protect the equipment
	    IF Mode <> MODE_AUTO THEN
	        FOR i := 1 TO N_LOADS DO
	            want := Mode = MODE_MANUAL AND Loads[i].ManualShed AND NOT Loads[i].ForceOn;
	            IF want AND NOT Loads[i].Shed AND Loads[i].TState_s >= Loads[i].MinOn_s THEN
	                Loads[i].Shed := TRUE;
	                Loads[i].TState_s := 0;
	                TAction_s := 0;
	                ShedCount := ShedCount + 1;
	            ELSIF NOT want AND Loads[i].Shed AND Loads[i].TState_s >= Loads[i].MinOff_s THEN
	                Loads[i].Shed := FALSE;
	                Loads[i].TState_s := 0;
	                TAction_s := 0;
	            END_IF;
	        END_FOR;
	        RETURN;
	    END_IF;


	// Auto: restore after the longest allowed off time, one load per step delay
	    IF TAction_s >= Par.StepDelay_s THEN
	        cand := 0;
	        FOR i := N_LOADS TO 1 BY -1 DO
	            IF cand = 0 AND Loads[i].Shed AND Loads[i].MaxOff_s > 0
	                AND Loads[i].TState_s >= Loads[i].MaxOff_s
	                AND Loads[i].TState_s >= Loads[i].MinOff_s
	            THEN
	                cand := i;
	            END_IF;
	        END_FOR;
	        IF cand > 0 THEN
	            Loads[cand].Shed := FALSE;
	            Loads[cand].TState_s := 0;
	            TAction_s := 0;
	        END_IF;
	    END_IF;


	// Auto: power to take off now so that the interval average meets the target
	    tRem := MAX(900 - Elapsed_s, Par.TRemMin_s);
	    IF MeterOk THEN
	        Need_kW := (Pred_kW - target) * 900.0 / DINT_TO_REAL(tRem);
	    ELSE
	        Need_kW := NEED_BLIND_KW;
	    END_IF;


	// Auto: shed or restore one load
	    IF Need_kW > NEED_EPS_KW THEN
	        // shed the first load in order that may go off and draws power
	        cand := 0;
	        FOR i := 1 TO N_LOADS DO
	            IF cand = 0
	                AND NOT Loads[i].Shed
	                AND Loads[i].Available
	                AND NOT Loads[i].ForceOn
	                AND Loads[i].TState_s >= Loads[i].MinOn_s
	                AND (Loads[i].PAct_kW >= Par.PUseful_kW OR NOT MeterOk)
	            THEN
	                cand := i;
	            END_IF;
	        END_FOR;
	        NoReserve := cand = 0;
	        IF cand > 0 AND TAction_s >= Par.StepDelay_s THEN
	            Loads[cand].Shed := TRUE;
	            Loads[cand].TState_s := 0;
	            TAction_s := 0;
	            ShedCount := ShedCount + 1;
	        END_IF;
	    ELSE
	        // restore the most important shed or still limited load
	        // (reverse order) if it fits
	        cand := 0;
	        FOR i := N_LOADS TO 1 BY -1 DO
	            IF cand = 0 AND Loads[i].Available
	                AND (Loads[i].Shed OR (Loads[i].Limited AND NOT Dim14a))
	            THEN
	                cand := i;
	            END_IF;
	        END_FOR;
	        IF cand > 0 THEN
	            headroom := (target - Par.Hyst_kW - Pred_kW) * 900.0 / DINT_TO_REAL(tRem);
	            IF Loads[cand].Shed THEN
	                IF (Dim14a AND Loads[cand].Is14a) OR Loads[cand].Limited THEN
	                    pBack := MIN(Loads[cand].PNom_kW, Par.Dim_kW);
	                ELSE
	                    pBack := Loads[cand].PNom_kW;
	                END_IF;
	                IF TAction_s >= Par.StepDelay_s
	                    AND Loads[cand].TState_s >= Loads[cand].MinOff_s
	                    AND headroom >= pBack
	                THEN
	                    Loads[cand].Shed := FALSE;
	                    Loads[cand].TState_s := 0;
	                    TAction_s := 0;
	                END_IF;
	            ELSIF TAction_s >= Par.StepDelay_s
	                AND headroom >= Loads[cand].PNom_kW - Par.Dim_kW
	            THEN
	                // from the dimmed level back to full power
	                Loads[cand].Limited := FALSE;
	                TAction_s := 0;
	            END_IF;
	        END_IF;
	    END_IF;
