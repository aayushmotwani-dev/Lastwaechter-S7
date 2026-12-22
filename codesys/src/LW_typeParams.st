TYPE LW_typeParams :
STRUCT
      Limit_kW : Real := 150.0;   // peak limit for the 15-min average
      Margin_kW : Real := 5.0;   // control target = limit - margin
      Hyst_kW : Real := 10.0;   // restore only with this much room below the target
      StepDelay_s : DInt := 10;   // wait between two switching actions
      TRemMin_s : DInt := 60;   // floor for the remaining time in the need formula
      PUseful_kW : Real := 0.5;   // a load drawing less is not worth shedding
      PMin_kW : Real := -5.0;   // plausible range of the grid power
      PMax_kW : Real := 400.0;
      Frozen_s : DInt := 10;   // energy counter stuck this long -> meter frozen
      Dim_kW : Real := 4.2;   // §14a EnWG minimum per device
      WbMax_A : Int := 16;
      WbDim_A : Int := 6;   // 3 x 230 V x 6 A = 4.14 kW, below 4.2 kW
   END_STRUCT
END_TYPE
