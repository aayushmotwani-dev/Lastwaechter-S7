TYPE ST_LWAlarm :
STRUCT
         F01_MeterComm : Bool;
         F02_MeterRange : Bool;
         F03_MeterFrozen : Bool;
         F04_SubComm : Bool;
         F05_Wb1Comm : Bool;
         F06_Wb2Comm : Bool;
         F07_LimitExceeded : Bool;   // latched until acknowledged
         F08_NoReserve : Bool;
         F09_CompForcedOn : Bool;
         F10_ClockNotSet : Bool;
         M01_Dim14a : Bool;
      END_STRUCT
END_TYPE
