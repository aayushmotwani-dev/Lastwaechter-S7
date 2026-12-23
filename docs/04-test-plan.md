# Lastwaechter S7: Test plan for PLCSIM

Version 0.1, December 2026. Not run yet: it needs TIA Portal and a PLCSIM that
can reach the PC over the network (docs/tia-notes.md).

## 1. Setup for all tests

- PLC program from plc/ compiled and loaded into PLCSIM (CPU 1214C G2), with
  a virtual Ethernet adapter to the PC.
- "LW_Comm".Conn[1..4] point to the PC's IP address on that adapter, ports
  5020-5023. InterfaceId is the hardware identifier of the CPU's PROFINET
  interface.
- Simulator on the PC: `python sim/modbus_sim.py --host 0.0.0.0 --start 07:30`
  at speed 1, so plant time and PLC time run at the same rate.
- PLC system time (UTC) set from the PC (NTP or set once in the online
  tools), and the time zone set in the CPU properties.
- "LW_Data".Mode = 1 (Auto), "LW_Data".SimWiring = TRUE, parameters at their
  defaults (spec section 4) unless a test says otherwise.
- Inputs in a SIM table: I0.0 DI_14aDim = 0, I0.1 DI_CompPressOk = 1,
  I0.2 DI_BtnAck = 0.
- A watch table with "LW_Interval_DB" (Pred_kW, Fault), "LW_Shed_DB"
  (Need_kW, NoReserve, ShedCount), "LW_Data".Loads[1..4].Shed and TState_s,
  "LW_Data".Alarm and the outputs Q0.0-Q0.6.

"Sim:" means a command typed into the simulator window. The status line of
the simulator shows the plant side (power, applied wallbox current, relay
states), the watch table the PLC side.

The right column names the unit test in sim/test_peak.py or
sim/test_modbus.py that checks the same rule in the Python reference. On top
of these, sim/test_monkey.py runs random days with faults and clock steps and
checks the rules of the spec after every second (docs/testing.md).

## 2. Test cases

| ID | Title | Steps | Expected result | Unit test |
|----|-------|-------|-----------------|-----------|
| T01 | Modbus round | Start PLC and simulator, wait 10 s. | F01-F06 off. GridP_kW, HpP_kW, CompP_kW, Wb1P_kW, Wb2P_kW in "LW_Modbus_DB" match the simulator status line within 1 kW. ErrorCount does not rise. | OverTcp.test_meter_frame |
| T02 | Wallbox setpoint | Watch the simulator status line. | wb1 and wb2 show 16 A applied. | OverTcp.test_wallbox_setpoint_reaches_plant |
| T03 | Shed order and step delay | Set Par.Limit_kW = 135 at about 08:05 plant time (both cars charging). | Loads go off in the order wallbox 2, wallbox 1, heat pump (if it runs), compressor (if it runs), at least 10 s apart. Simulator shows 0 A on the wallboxes, sg=10, block=1. | Shedding.test_order_and_step_delay |
| T04 | Load without power is skipped | Start the simulator with `--start 07:00` (no cars yet). Set Limit_kW = 135. | The wallboxes (status 0, 0 kW) are not shed. The first load shed is the heat pump or the compressor, whichever is running. | Shedding.test_load_without_power_is_skipped |
| T05 | Wallbox not answering | Sim: `wb2 off`. Then set Limit_kW = 135. | After about 5 s F06 is on and Loads[1].Available = FALSE. Wallbox 2 is not shed; wallbox 1 is shed first. After 30 s the simulator shows 6 A on wallbox 2 (failsafe). Sim: `wb2 on` clears F06. | Shedding.test_unavailable_load_is_skipped |
| T06 | No reserve | Limit_kW = 60 (base load alone is above it). | All loads that run are shed, then F08 = TRUE while Need_kW > 0. | Shedding.test_no_reserve_when_all_shed |
| T07 | Min on time | Manual mode. Set ManualShed of the heat pump to TRUE, then FALSE after 5 min, then TRUE again at once. | The heat pump goes off, comes back after it has been off 300 s, and goes off again only after it has been on 600 s (watch TState_s). | Shedding.test_min_on_time, Modes.test_manual |
| T08 | Min off time | Auto mode, Limit_kW = 135 until the heat pump is shed, then Limit_kW = 150 at once. | The heat pump stays off until TState_s = 300 s even though there is room. | Shedding.test_min_off_time |
| T09 | Hysteresis and restore order | After T03, set Limit_kW back to 150. | Loads come back one at a time, compressor first, wallbox 2 last, at least 10 s apart, each only when the room below 135 kW is at least its nominal power. | Shedding.test_hysteresis, Shedding.test_restore_most_important_first |
| T10 | Max off time | Limit_kW = 60. Wait 30 min. | The compressor comes back after 600 s off, the heat pump after 1800 s, even though Need_kW > 0, each at least 10 s after the last action. Each goes off again after its min on time. | Shedding.test_max_off_time, EdgeCases.test_max_off_one_load_per_step |
| T11 | Low air pressure | With the compressor shed, set I0.1 = 0. | Compressor released at once (Q0.0 = 0, sim block=0), F09 on, it is not shed again while I0.1 = 0. | Shedding.test_force_on, Alarms.test_each_code |
| T12 | §14a dimming | Mode Auto, both cars charging. Set I0.0 = 1 for 5 min, then 0. | Simulator: both wallboxes 6 A, about 4.1 kW each; heat pump 4.2 kW; dim=1. Q0.3 on, M01 on. The interval record shows Dim_s = 300 (or split over two records). After I0.0 = 0 the wallboxes go back to 16 A one at a time, at least 10 s apart, and only when there is room (T29). | Dimming14a.test_outputs, DimmingEnds.test_release_one_at_a_time, Alarms.test_each_code |
| T13 | §14a in Off and Manual | Repeat T12 in Mode 0 and Mode 2. | Same wallbox limits in both modes. After I0.0 = 0 both go back to 16 A at once. | Dimming14a.test_outputs, DimmingEnds.test_off_mode_releases_at_once |
| T14 | §14a restore uses 4.2 kW | With I0.0 = 1, shed wallbox 1 (Limit_kW low), then raise Limit_kW so that the room is between 4.2 and 11 kW. | Wallbox 1 comes back (counted at 4.2 kW). With I0.0 = 0 and the same room it stays off. | Dimming14a.test_restore_counts_dimmed_power |
| T15 | SG Ready and compressor relays | Shed the heat pump and the compressor (Manual mode). | Q0.1 = 1, Q0.2 = 0, Q0.0 = 1. Simulator: sg=10, block=1, heat pump 0 kW, compressor 0 kW. | Dimming14a.test_sg_ready_and_compressor, OverTcp.test_wiring_word |
| T16 | Grid meter lost | Sim: `meter off`. After 1 min: `meter on`. | After about 5 s F01 on and Need_kW = 9999. All loads that may go off are shed 10 s apart, including wallboxes with no car. After `meter on` F01 clears and loads come back as in T09. The record of this quarter hour has Valid = FALSE. | Shedding.test_blind_mode_sheds_everything, MeterCheck.test_comm_loss_holds_last_value |
| T17 | Grid power implausible | Sim: `meter bad` (reports 9999 kW). Then `meter good`. | F02 on, same fallback as T16. | MeterCheck.test_out_of_range |
| T18 | Grid meter frozen | Sim: `meter freeze`. Then `meter run`. | About 10 s later F03 on, fallback. Clears after `meter run`. | MeterCheck.test_frozen_counter |
| T19 | Sub-meter lost | Sim: `sub off`. | After about 5 s F04 on. Loads[3] and Loads[4].PAct_kW show 9 and 22 kW. | Alarms.test_each_code (load mapping in OB1 has no unit test) |
| T20 | Mode Off | Shed loads with a low limit, then set Mode = 0. | Each shed load comes back once its min off time has passed. Nothing is shed in Off. | Modes.test_off_restores_after_min_off |
| T21 | Interval record | Run across two quarter-hour boundaries. | First record after start-up: Valid = FALSE. Second: Valid = TRUE, Energy_kWh = PAvg_kW x 0.25, PAvg_kW within 1 % of the average of the simulator's grid power over the same 15 min, ShedEvents = ShedCount difference. | IntervalRecord.test_records |
| T22 | Limit exceeded alarm | Mode 0, Limit_kW = 100, wait for a quarter hour to close. | F07 on, Q0.5 on, Q0.6 off. Stays on until I0.2 is pressed. | Alarms.test_f07_latched_until_ack, Day.test_manager_keeps_the_limit (opposite case) |
| T23 | Midnight | Set the PLC system time to 23:44:00 UTC. Wait until 00:00:30 UTC. | The record closed at 23:45 is invalid because of the clock jump. The record with Index = 95 (23:45-00:00) is valid, and the next interval has index 0. | IntervalRecord.test_midnight |
| T24 | One hour in Auto | Simulator `--start 07:30`, Auto, defaults. Run 1 h. | No valid record above 150 kW. Compare with the Python day run (`python sim/plant.py`), which gives about 141 kW as the highest average in Auto. | Day.test_manager_keeps_the_limit |
| T25 | PLC stop | Stop the PLCSIM CPU while loads are shed. | All Q outputs 0: compressor and heat pump released, collective fault relay de-energised. The simulator shows 6 A on both wallboxes after 30 s. Judge the relays by the Q outputs: the simulator keeps the last relay word it received. | (wiring rule, spec section 7) |
| T26 | Wallbox ignores setpoint | Sim: `wb1 stuck`. Shed wallbox 1 (Limit_kW = 135). Then `wb1 free`. | The simulator keeps the old current in use on wallbox 1 (16 A, after 30 s its 6 A fallback) while the setpoint is 0 A. After about 5 s F05 is on and Loads[2].Available = FALSE. After `wb1 free` the setpoint is taken over and F05 clears. | OverTcp.test_stuck_wallbox_keeps_old_current |
| T27 | Silent device does not delay the meter | Sim: `wb1 off` and `wb2 off`. Watch F01 and ErrorCount for 2 min. | F05 and F06 on, F01 stays off. ErrorCount rises by about one per wallbox read slot. If F01 trips, measure the time between two meter reads (connection timeout of MB_CLIENT) and note it. | (Modbus FB, no unit test) |
| T28 | Clock stepped back | At hh:14:59 set the PLC clock back by 1 s, twice in a row, across the quarter-hour boundary. | One record for the quarter hour, not two. PAvg_kW matches the average grid power; Energy_kWh is about 0.2 % above PAvg_kW x 0.25, because two seconds were counted twice. | IntervalRecord.test_clock_stepped_back, ClockEdges.test_small_steps_do_not_change_the_average |
| T29 | §14a end with little room | Mode Auto, both cars charging, Limit_kW so that the room below 135 kW is about 5 kW. I0.0 = 1 for 1 min, then 0. | Both wallboxes stay at 6 A after I0.0 = 0, since 6.8 kW of room is needed per wallbox. Raise Limit_kW: wallbox 1 goes to 16 A first, wallbox 2 at least 10 s later. | DimmingEnds.test_stays_dimmed_without_room, DimmingEnds.test_shed_and_limited_comes_back_dimmed |
| T30 | Clock jump of one hour | At about hh:07 set the PLC system time 1 h ahead. | The record of the running quarter hour and the one after the jump are invalid; the next one is valid. Right after the jump Pred_kW is close to GridP_kW, not half of it. | ClockEdges.test_jump_forward_one_hour, ClockEdges.test_jump_back_one_hour |
| T31 | Restart in a quarter hour | Limit_kW = 135. At about hh:07:30 switch the PLCSIM CPU to STOP and back to RUN. | After the restart Pred_kW is close to GridP_kW and shedding starts within 10 s. The first record is invalid. | ClockEdges.test_start_in_the_middle_predicts_the_present_power |
| T32 | Daylight saving change | In the CPU properties set the start of daylight saving to today's weekday and week, at the next full hour. Run over that hour. | Index runs on without a gap (UTC) and all records are valid. EndTime jumps by 1 h. | (UTC clock, spec section 10.1) |
| T33 | PLC clock not set | In the online tools set the PLC system time to a day in 2024, wait 5 s, then set it back to the right time. | F10 on, Q0.5 on, Q0.6 off while the year is 2024; the per-second logic keeps running. F10 and the fault lamp clear once the time is right. The quarter hours around both clock steps are invalid. | Alarms.test_f10_clock_not_set |

## 3. Not covered here

- Real Modbus devices, cable faults and network load.
- Timing of MB_CLIENT under load (cycle time with four connections).
- The HMI.
- PV export and powers exactly on the target or the hysteresis edge: the
  plant model has no PV and cannot hold a power to 0.01 kW. These are covered
  by MeterEdges.test_pv_export and the EdgeCases tests only.
