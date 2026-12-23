# Runs Lastwaechter.project in the CODESYS integrated simulation (PLCWinNT) and
# checks the key scenarios of sim/test_peak.py. Expected values are the ones the
# Python model gives for the same inputs. Start with Test-PLC.cmd.
# With PauseClock set, StepOnce advances exactly one simulated second, so the
# step counts below match the Python tests second by second.
import scriptengine as se
import os,sys,shutil,tempfile,traceback,codecs
here=os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else __file__))
log=codecs.open(os.path.join(here,'last-test.log'),'w','utf8')
checks=[0]
def note(s):
    log.write(unicode(s)+'\n')
    log.flush()
def test(plc):
    def read(k):
        return str(plc.read_value('PLC_PRG.'+k)).strip().upper().split('#')[-1]
    def write(k,v):
        plc.set_prepared_value('PLC_PRG.'+k,str(v))
        plc.write_prepared_values()
        se.system.delay(400)   # read_value lags by about 200 ms
    def done(k,actual,ok,want):
        checks[0]+=1
        note('%s=%s expected %s'%(k,actual,want))
        assert ok,k
    def check(k,v,polls=50):
        for i in range(polls):
            if read(k)==v:break
            se.system.delay(110)
        actual=read(k)
        done(k,actual,actual==v,v)
    def near(k,v,tol):
        actual=float(read(k))
        done(k,actual,abs(actual-v)<=tol,'%s +-%s'%(v,tol))
    def shown(k,v):
        # a display text or flag of the operator panel, from the PanelText program
        want="'%s'"%v if isinstance(v,str) else str(v).upper()
        for i in range(30):
            actual=str(plc.read_value('PanelText.'+k)).strip()
            if actual==want:break
            se.system.delay(110)
        done('PanelText.'+k,actual,actual==want,want)
    def step(n):
        s0=int(read('secOfDay'))
        for i in range(n):
            plc.set_prepared_value('PLC_PRG.StepOnce','TRUE')
            plc.write_prepared_values()
            se.system.delay(60)
        # Online reads lag up to about 200 ms behind the scan: wait for the
        # count to arrive, but still fail on a lost or an extra step.
        for k in range(20):
            se.system.delay(50)
            s1=int(read('secOfDay'))
            if (s1-s0)%86400>=n:break
        assert (s1-s0)%86400==n,'lost a step: %d to %d, StepOnce %s'%(s0,s1,read('StepOnce'))
    def run_until(k,target):
        # fast clock: one simulated second every second scan
        write('Period','T#1MS')
        write('PauseClock','FALSE')
        for i in range(600):
            if int(read(k))>=target:break
            se.system.delay(150)
        write('PauseClock','TRUE')
        write('Period','T#100MS')
    def fresh():
        plc.stop()
        plc.reset(se.ResetOption.Cold)
        plc.start()
        se.system.delay(500)

    fresh()
    check('LW_Data.Alarm.F10_ClockNotSet','FALSE')
    check('DQ_LampFault','FALSE')
    write('PauseClock','TRUE')
    write('Base_kW','47.0')
    step(1)
    near('Meters.GridP_kW',100.0,0.001)

    note('-- test_start_in_the_middle_predicts_the_present_power')
    write('secOfDay','1800')
    near('IntervalFB.Pred_kW',100.0,0.01)
    check('IntervalFB.Elapsed_s','0')
    step(5)
    near('IntervalFB.Pred_kW',100.0,0.01)
    check('IntervalFB.Elapsed_s','5')

    note('-- test_back_five_seconds_over_the_boundary: clock set back is held')
    logNext=read('LW_Data.LogNext')
    write('secOfDay','1799')
    check('IntervalFB.Elapsed_s','5')
    step(7)
    check('IntervalFB.Elapsed_s','6')
    check('LW_Data.LogNext',logNext)

    note('-- test_release_one_at_a_time: staggered release after the 14a signal')
    write('DI_14aDim','TRUE')
    step(1)
    check('LW_Data.Wb1Set_A','6')
    check('LW_Data.Wb2Set_A','6')
    check('DQ_LampDim','TRUE')
    write('DI_14aDim','FALSE')
    step(1)
    check('LW_Data.Wb1Set_A','16')
    check('LW_Data.Wb2Set_A','6')
    step(9)
    check('LW_Data.Wb2Set_A','6')
    step(1)
    check('LW_Data.Wb2Set_A','16')

    note('-- F05 F06: wallbox does not take over the setpoint for 5 s')
    write('Wb1Stuck','TRUE')
    write('Wb2Stuck','TRUE')
    write('DI_14aDim','TRUE')
    step(1)
    check('LW_Data.Alarm.F05_Wb1Comm','TRUE',90)
    check('LW_Data.Alarm.F06_Wb2Comm','TRUE')
    check('LW_Data.Loads[2].Available','FALSE')
    shown('alarmText','F05 Wallbox 1 not under control, and 2 more in the list')
    shown('hideRed',False)
    shown('hideAlarm[6]',False)
    shown('loadState[2]','NO CONTROL')
    shown('hideNoComm[2]',False)
    shown('loadState[1]','NO CONTROL')
    write('Wb1Stuck','FALSE')
    write('Wb2Stuck','FALSE')
    check('LW_Data.Alarm.F05_Wb1Comm','FALSE')
    check('LW_Data.Alarm.F06_Wb2Comm','FALSE')
    write('DI_14aDim','FALSE')

    note('-- test_min_off_time, test_min_on_time (Manual mode)')
    write('LW_Data.Mode','2')
    write('LW_Data.Loads[1].ManualShed','TRUE')
    step(1)
    check('LW_Data.Wb2Set_A','0')
    shown('modeText','MANUAL')
    shown('loadState[1]','[ ] SHED')
    shown('nextText','Mode MANUAL: loads are shed only by hand.')
    write('LW_Data.Loads[1].ManualShed','FALSE')
    step(59)
    check('LW_Data.Wb2Set_A','0')
    step(1)
    check('LW_Data.Wb2Set_A','16')
    write('LW_Data.Loads[1].ManualShed','TRUE')
    step(119)
    check('LW_Data.Wb2Set_A','16')
    step(1)
    check('LW_Data.Wb2Set_A','0')
    write('LW_Data.Loads[1].ManualShed','FALSE')

    note('-- test_f10_clock_not_set')
    write('SimYear','2024')
    check('LW_Data.Alarm.F10_ClockNotSet','TRUE')
    shown('alarmText','F10 PLC clock not set')
    shown('nextText','Set the PLC clock. Until then the quarter hours do not match the meter.')
    check('DQ_AlarmRelay','FALSE')
    write('SimYear','2025')
    check('LW_Data.Alarm.F10_ClockNotSet','FALSE')
    write('ClockFail','TRUE')
    check('LW_Data.Alarm.F10_ClockNotSet','TRUE')
    e=int(read('IntervalFB.Elapsed_s'))
    step(3)
    check('IntervalFB.Elapsed_s',str(e))
    write('ClockFail','FALSE')
    step(1)
    check('IntervalFB.Elapsed_s',str(e+4))

    note('-- test_impossible_values_hold_the_last_good_one: NaN')
    write('LW_Data.Mode','0')
    step(1)
    pred=float(read('IntervalFB.Pred_kW'))
    write('MeterNaN','TRUE')
    step(1)
    check('LW_Data.Alarm.F02_MeterRange','TRUE')
    shown('nextText','Check the grid meter and the network.')
    shown('hideFallback',False)
    shown('hideShedAll',True)
    near('IntervalFB.Pred_kW',pred,0.01)
    write('MeterNaN','FALSE')
    step(1)
    check('LW_Data.Alarm.F02_MeterRange','FALSE')

    note('-- test_records, test_f07_latched_until_ack: valid UTC quarter hour over the limit')
    write('Base_kW','110.0')
    s=int(read('secOfDay'))
    start=(s//900+1)*900
    # test_small_steps_do_not_change_the_average: a clock correction of -9 s
    run_until('secOfDay',start+300)
    write('secOfDay',str(int(read('secOfDay'))-9))
    run_until('secOfDay',start+905)
    last=(int(read('LW_Data.LogNext'))+95)%96
    check('LW_Data.Records[%d].Index'%last,str(start//900))
    check('LW_Data.Records[%d].Valid'%last,'TRUE')
    near('LW_Data.Records[%d].PAvg_kW'%last,163.0,0.01)
    check('LW_Data.Alarm.F07_LimitExceeded','TRUE')
    shown('alarmText','F07 15-min limit exceeded')
    shown('nextText','Read the log to find what ran, then press Acknowledge F07.')
    shown('validText','VALID')
    write('DI_BtnAck','TRUE')
    check('LW_Data.Alarm.F07_LimitExceeded','FALSE')
    write('DI_BtnAck','FALSE')

    note('-- test_max_off_time, test_no_reserve_when_all_shed (Auto)')
    write('Base_kW','200.0')
    write('LW_Data.Mode','2')
    write('LW_Data.Loads[4].ManualShed','TRUE')
    step(1)
    check('DQ_CompBlock','TRUE')

    note('-- test_low_pressure_releases_the_compressor_without_the_second_tick')
    write('ClockFail','TRUE')
    write('DI_CompPressOk','FALSE')
    check('DQ_CompBlock','FALSE')
    check('LW_Data.Loads[4].Shed','TRUE')
    write('DI_CompPressOk','TRUE')
    check('DQ_CompBlock','TRUE')
    write('ClockFail','FALSE')
    write('LW_Data.Loads[4].ManualShed','FALSE')
    write('LW_Data.Mode','1')
    run_until('LW_Data.Loads[4].TState_s',560)
    t=int(read('LW_Data.Loads[4].TState_s'))
    done('Loads[4].TState_s',t,t<599,'< 599')
    step(599-t)
    check('DQ_CompBlock','TRUE')
    check('LW_Data.Alarm.F08_NoReserve','TRUE')
    step(1)
    check('DQ_CompBlock','FALSE')

    note('-- free-running clock: dim, meter faults, shedding, pressure override')
    fresh()
    shown('alarmText','No active alarm')
    shown('hideRed',True)
    shown('modeText','AUTO')
    write('DI_14aDim','TRUE')
    check('DQ_LampDim','TRUE')
    check('LW_Data.Wb1Set_A','6')
    write('DI_14aDim','FALSE')
    write('Meters.MeterFault','TRUE')
    check('LW_Data.Alarm.F01_MeterComm','TRUE')
    shown('hideShedAll',False)
    write('Meters.MeterFault','FALSE')
    check('LW_Data.Alarm.F01_MeterComm','FALSE')
    write('FreezeMeter','TRUE')
    check('LW_Data.Alarm.F03_MeterFrozen','TRUE')
    write('FreezeMeter','FALSE')
    check('LW_Data.Alarm.F03_MeterFrozen','FALSE')
    write('Base_kW','165.0')
    check('DQ_LampShed','TRUE')
    write('DI_CompPressOk','FALSE')
    check('DQ_CompBlock','FALSE')
    check('LW_Data.Alarm.F09_CompForcedOn','TRUE')
    shown('loadState[4]','FORCED ON (pressure low)')
    shown('pressText','LOW')
    shown('hideAlarm[9]',False)
    note('Lastwaechter SIMULATION PASS, %d checks'%checks[0])

n='Lastwaechter'
tmp=tempfile.mkdtemp()
path=os.path.join(tmp,n+'.project')
shutil.copy(os.path.join(here,n+'.project'),path)
p=se.projects.open(path,update_flags=se.VersionUpdateFlags.NoUpdates|se.VersionUpdateFlags.SilentMode)
try:
    dev=p.find('Device',False)[0]
    dev.set_simulation_mode(True)
    if not dev.get_simulation_mode():raise RuntimeError('No simulation')
    app=p.active_application
    app.build()
    with se.online.create_online_application(app) as plc:
        plc.timeout=15000
        plc.login(se.OnlineChangeOption.Never,False)
        assert plc.is_logged_in
        try:
            plc.start()
            test(plc)
        finally:
            plc.stop()
            plc.logout()
except:
    note(traceback.format_exc())
    raise
finally:
    p.close()
    log.close()
    shutil.rmtree(tmp,ignore_errors=True)
