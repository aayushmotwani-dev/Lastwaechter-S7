# Siemens version: notes for TIA Portal

The SCL, UDT and DB sources in `plc/` are written for a CPU 1214C G2 in TIA
Portal V21.1 with STEP 7 Basic and S7-PLCSIM V9. They are compared line by
line with `sim/peak.py` and ported to CODESYS in `codesys/`, but they have not
been compiled in TIA Portal yet. Not done yet: the PLCSIM test plan in
`docs/04-test-plan.md` and the WinCC Unified screens in `docs/05-hmi.md`.

## Importing the PLC sources

The files in plc/ are external source files. They are added under "External
source files" and turned into blocks with "Generate blocks from source", in
the order of their numbers: types, global DBs, the three FBs, instance DBs,
OB1. Create the PLC tags (I/O names) by hand from docs/02-io-list.md first,
because OB1 uses them.

## PLCSIM and Modbus TCP

The PLC talks Modbus TCP to the simulator on the PC. For that the simulated CPU
needs a network connection to the PC (a virtual Ethernet adapter, in S7-PLCSIM
Advanced). Whether S7-PLCSIM V9 offers this for the S7-1200 G2 is still to be
confirmed. Until then only the Python side of the Modbus link is tested.

## Siemens instructions used, and what has been checked

Checked against Siemens application example 102020340, "Modbus/TCP with
MB_CLIENT and MB_SERVER", V3.0 (07/2019):

- MB_CLIENT parameters REQ, DISCONNECT, MB_MODE (USInt), MB_DATA_ADDR (UDInt),
  MB_DATA_LEN (UInt), MB_DATA_PTR (Variant), CONNECT (Variant) and outputs
  DONE, BUSY, ERROR, STATUS (Word).
- REQ is level-controlled: requests are sent as long as it is TRUE.
- MB_MODE 101-116 selects the function code directly, with a 0-based address.
- One instance and one connection ID per server connection.
- TCON_IP_v4 fields: InterfaceId, ID (1-4095), ConnectionType 11 (TCP),
  ActiveEstablished, RemoteAddress.ADDR[1..4], RemotePort, LocalPort (0 = any).
- The data buffer may be in a global DB with optimized access.

Not checked yet (to confirm in the TIA Portal help or by compiling):

1. MB_MODE 104/106 not confirmed by Siemens docs; the example only lists
   103 and 116. Fallback: MB_MODE 0 with MB_DATA_ADDR 30001 (read input
   registers) and MB_MODE 1 with MB_DATA_ADDR 40001 (write holding register).
2. MB_CLIENT on the CPU 1214C G2 and its number of parallel connections.
3. The exact formal parameter names of MB_CLIENT in the TIA V21 version (the
   example shows them through a wrapper FB).
4. CONNECT and MB_DATA_PTR pointing into the global DB "LW_Comm", and DB start
   values for TCON_IP_v4 (HW_ANY, CONN_OUC) written as plain numbers.
5. InterfaceId 64 must match the HW ID of the 1214C G2 PROFINET port
   (device configuration, system constants).
6. RD_SYS_T and RD_LOC_T: call form `#ret := RD_SYS_T(OUT => #now);` and
   the meaning of the return value. OB1 treats a negative value (16#8xxx)
   as an error: for RD_SYS_T it skips the per-second logic and sets F10, for
   RD_LOC_T it stores the UTC time in the log instead. That RD_SYS_T returns
   UTC is also to be confirmed. Local time needs the time zone set in the
   CPU.
7. TON_TIME as the type of a multi-instance TON in SCL.
8. Conversions SHL, WORD_TO_DWORD, DWORD_TO_DINT, DWORD_TO_UDINT,
   DINT_TO_REAL, INT_TO_WORD, USINT_TO_DINT, DINT_TO_INT, and MIN/MAX with
   named parameters IN1/IN2.
9. VAR CONSTANT in an FB, RETURN inside a REGION, and the OB1 inputs
   Initial_Call and Remanence.
10. Source file format: TYPE in .udt, DATA_BLOCK in .db, and instance DBs
    declared in a source file.
11. Retentive memory: "LW_Data" is NON_RETAIN in this version, so HMI changes
    to Par and the log are lost at power-off. Decide in TIA which parts to
    make retentive.
12. MB_CLIENT receive timeout: LW_Modbus sets the static tag `Rcv_Timeout`
    of each instance to 0.5 (seconds, Real). The name and unit come from
    third-party descriptions, not from Siemens documents, and the defaults
    given there differ. If the tag does not exist, delete that region; the
    meter then needs a longer fault time than 5 s (test T27).
13. That BUSY of MB_CLIENT stays TRUE until a reply or the receive timeout,
    so LW_Modbus can wait for it before starting the next job.
14. WORD_TO_INT for the wallbox "current in use" register.
15. WinCC Unified: the control names in docs/05-hmi.md, and whether a
    discrete alarm can be triggered by a Bool tag or needs a Word and a bit
    number.
16. Rounding of the 32-bit Real energy sum: the 0.1 kW band (spec section 6)
    is based on a Python model of 32-bit arithmetic, not on the PLC.
