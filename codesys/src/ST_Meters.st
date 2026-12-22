TYPE ST_Meters :
STRUCT
    GridP_kW : REAL;
    GridE_Wh : UDINT;
    Wb1P_kW : REAL;
    Wb2P_kW : REAL;
    HpP_kW : REAL;
    CompP_kW : REAL;
    Wb1InUse_A, Wb2InUse_A : INT;   // current limit the wallbox reports as in use
    Wb1Fault, Wb2Fault, SubFault, MeterFault : BOOL;   // device does not answer
END_STRUCT
END_TYPE
