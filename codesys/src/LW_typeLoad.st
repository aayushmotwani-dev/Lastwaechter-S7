TYPE LW_typeLoad :
STRUCT
      Name : STRING(16);
      PNom_kW : Real;   // power drawn when running, used to judge a restore
      MinOn_s : DInt;
      MinOff_s : DInt;
      MaxOff_s : DInt;   // 0 = no limit
      Is14a : Bool;   // controllable consumer under §14a EnWG
      PlcDims : Bool;   // the PLC sets the dimmed level itself (wallbox current)
      PAct_kW : Real;   // measured by the sub-meter or the wallbox
      Available : Bool := TRUE;   // device answers on Modbus
      ForceOn : Bool;   // process needs the load now (air pressure low)
      ManualShed : Bool;   // HMI command, used in Manual mode
      Shed : Bool;   // result: TRUE = load is shed
      Limited : Bool;   // held at the dimmed level until there is room again
      TState_s : DInt := 1000000;   // seconds since the last switch
   END_STRUCT
END_TYPE
