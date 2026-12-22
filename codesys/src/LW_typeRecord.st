TYPE LW_typeRecord :
STRUCT
      Index : Int;   // quarter hour of the day, 0 = 00:00-00:15
      Energy_kWh : Real;
      PAvg_kW : Real;
      PMax_kW : Real;   // highest 1-s value
      ShedEvents : DInt;
      Dim_s : DInt;   // seconds with the §14a signal active
      Valid : Bool;   // FALSE: incomplete or meter fault during the interval
      EndTime : TIME;   // simulated time of day when the record was stored
   END_STRUCT
END_TYPE
