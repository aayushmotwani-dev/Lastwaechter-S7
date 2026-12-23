TYPE ST_LW_Data :
STRUCT
    Par : LW_typeParams;
    Mode : Int := 1;   // 0 Off, 1 Auto, 2 Manual
    Loads : Array[1..4] of LW_typeLoad;   // shed order: 1 is shed first
    Records : Array[0..95] of LW_typeRecord;   // ring buffer, one day of quarter hours
    LogNext : Int;
    LastTod : DInt := -1;
    Wb1Set_A : Int;
    Wb2Set_A : Int;
    Alarm : ST_LWAlarm;
END_STRUCT
END_TYPE
