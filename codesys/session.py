# Live link between the CODESYS integrated simulation and the Unity player.
# Runs in the CODESYS IronPython 2.7 runtime. Protocol: see README.md, "Live link".
import scriptengine as se
import os,sys,shutil,tempfile,traceback,time,re
from System.Diagnostics import Process,ProcessStartInfo
from System.Net import IPAddress
from System.Net.Sockets import TcpListener
from System.IO import StreamReader,StreamWriter
from System.Text import UTF8Encoding
here=os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else __file__))
root=os.path.dirname(here)
name=os.path.basename(root).split('-')[0]
lt=name=='Lichttest'
assert name in ('Lichttest','Lastwaechter')
qa=os.environ.get('TWIN_TEST','')=='1'
log=open(os.path.join(here,'closed-loop-test.log' if qa else 'live.log'),'w')
def note(v):
 log.write(str(v)+'\n')
 log.flush()
tmp=tempfile.mkdtemp(prefix='UnityPLC')
fields=('Hmi.stepNo DQ_ClampClose DQ_PinsDown DI_GuardClosed DI_PartPresent DQ_TestPower Hmi.uNow Hmi.iNow Hmi.luxNow DQ_LampGreen DQ_LampYellow DQ_LampRed DI_RejectSlot Hmi.okCount Hmi.nokCount Hmi.warning Hmi.fault'
 ' DI_ClampClosed DI_ClampOpen DI_PinsDown DI_PinsUp DQ_StartLamp DQ_RejectUnlock DQ_Horn DI_EStopOk' if lt else
 'secOfDay Meters.GridP_kW IntervalFB.Pred_kW DQ_CompBlock DQ_HpSG1 LW_Data.Wb1Set_A LW_Data.Wb2Set_A DQ_LampDim DQ_LampShed DQ_LampFault Meters.GridE_Wh'
 ' LW_Data.Alarm.F01_MeterComm LW_Data.Alarm.F02_MeterRange LW_Data.Alarm.F03_MeterFrozen LW_Data.Alarm.F04_SubComm LW_Data.Alarm.F05_Wb1Comm'
 ' LW_Data.Alarm.F06_Wb2Comm LW_Data.Alarm.F07_LimitExceeded LW_Data.Alarm.F08_NoReserve LW_Data.Alarm.F09_CompForcedOn LW_Data.Alarm.F10_ClockNotSet'
 ' IntervalFB.Elapsed_s IntervalFB.Energy_kWh IntervalFB.Record.PAvg_kW IntervalFB.Record.Valid').split()+['PlcMs']
START_TOD=7*3600   # the Lastwaechter live day starts at 07:00, when the base load is high
if not lt:
 # One source for the day profile: BASE_PROFILE is read from sim/plant.py,
 # which is Python 3 and cannot be imported here.
 src=open(os.path.join(root,'sim','plant.py')).read()
 block=re.search(r'BASE_PROFILE = \[(.*?)\]',src,re.S).group(1)
 profile=[(float(h),float(p)) for h,p in re.findall(r'\(([\d.]+),\s*([\d.]+)\)',block)]
 assert len(profile)>2
 def base_kw(tod):
  h=tod/3600.0
  for (h0,p0),(h1,p1) in zip(profile,profile[1:]):
   if h0<=h<=h1:return p0+(p1-p0)*(h-h0)/(h1-h0)
  return profile[-1][1]
def snapshot(p):
 # One scan-consistent reply instead of single reads that span several scans.
 obj=[o for o in p.find('PLC_PRG',True) if hasattr(o,'textual_implementation')][0]
 obj.textual_declaration.replace(obj.textual_declaration.text+'\r\nVAR UnityState, UnityBuf : STRING(255); END_VAR\r\n')
 # Built in UnityBuf and copied once at the end, so a read from the IDE
 # never sees a half-built string while the task runs.
 lines=["UnityBuf := '';"]
 for key in fields:
  if key=='PlcMs':expr='TO_STRING(TIME_TO_UDINT(TIME()))'
  elif key.startswith(('DI_','DQ_','LW_Data.Alarm')) or key.endswith('.Valid'):expr="SEL("+key+",'0','1')"
  else:expr='TO_STRING('+key+')'
  lines.append("UnityBuf := CONCAT(UnityBuf, "+expr+");")
  if key!=fields[-1]:lines.append("UnityBuf := CONCAT(UnityBuf, ' ');")
 lines.append("UnityState := UnityBuf;")
 obj.textual_implementation.replace(obj.textual_implementation.text+'\r\n'+'\r\n'.join(lines))
def loop(plc):
 prev={}
 def put(k,v):
  if k!='StepOnce' and prev.get(k)==v:return
  prev[k]=v
  plc.set_prepared_value('PLC_PRG.'+k,str(v))
 listener=TcpListener(IPAddress.Loopback,0)
 listener.Start()
 port=listener.LocalEndpoint.Port
 # LIVE_PLAYER replaces the Unity player, to test the link without Unity.
 exe=os.environ.get('LIVE_PLAYER') or os.path.join(root,'LocalDemo',name+'.exe')
 psi=ProcessStartInfo(exe,'-livePort %d -screen-fullscreen 0 -logFile "%s"%s'%(port,os.path.join(here,'live-player.log'),' -testLoop' if qa else ''))
 psi.UseShellExecute=False
 # A compatibility layer of the IDE (such as DPI scaling) would be inherited
 # and make Windows stretch the player's window, so its text comes out blurred.
 layer=os.environ.get('__COMPAT_LAYER')
 if layer:
  note('Not passed to the player: __COMPAT_LAYER='+layer)
  psi.EnvironmentVariables.Remove('__COMPAT_LAYER')
 proc=Process.Start(psi)
 note('Player PID %d, port %d'%(proc.Id,port))
 last=started=time.time()
 count=0
 client=None
 tod=START_TOD
 wh=None
 prior=None
 longest=0
 try:
  while not proc.HasExited:
   if time.time()-last>35:raise RuntimeError('No player heartbeat')
   if client is None:
    if listener.Pending():
     client=listener.AcceptTcpClient()
     client.NoDelay=True
     stream=client.GetStream()
     reader=StreamReader(stream,UTF8Encoding(False))
     writer=StreamWriter(stream,UTF8Encoding(False))
     writer.NewLine='\n'
     writer.AutoFlush=True
     last=time.time()
    else:se.system.delay(15)
    continue
   if not stream.DataAvailable:
    se.system.delay(2)
    continue
   line=reader.ReadLine()
   if line is None:break
   a=map(int,line.split())
   if lt:
    for key,b in zip('partIn guardOpen fLedDim estop start reset putInReject'.split(),a[:7]):
     put('SimCtrl.'+key,'TRUE' if b else 'FALSE')
    if a[4]:put('Hmi.serial',"'U%08d'"%a[7])
   else:
    if count==0:put('secOfDay',START_TOD)
    loads=sum(a[1:5])/1000.0
    # The player's own base is 87 kW, or 165 kW with its "Base 165 kW" button.
    # That step stays, as an extra load on top of the factory day profile.
    extra=max(0.0,a[0]/1000.0-loads-87.0)
    grid=base_kw(tod)+extra+loads
    if wh is None:wh=float(a[5])
    wh+=grid/3.6
    put('Meters.GridP_kW','%.3f'%grid)
    for k,v in zip('Meters.CompP_kW Meters.HpP_kW Meters.Wb1P_kW Meters.Wb2P_kW'.split(),a[1:5]):put(k,'%.3f'%(v/1000.0))
    put('Meters.GridE_Wh',int(wh))
    for k,b in zip('DI_14aDim DI_CompPressOk Meters.MeterFault'.split(),a[6:9]):put(k,'TRUE' if b else 'FALSE')
    put('LW_Data.Par.Limit_kW',a[9])
    put('DI_BtnAck','TRUE' if a[10] else 'FALSE')
    put('ManualMeter','TRUE')
    put('PauseClock','TRUE')
    put('StepOnce','TRUE')
   if count==0 or not lt or a!=prior:
    try:plc.write_prepared_values()
    except ValueError as e:
     # CODESYS sometimes drops an old reference in its prepared list after
     # a few minutes online. Prepare every value again and write once more.
     note('Write retried after: %s (%d prepared)'%(str(e).splitlines()[0],len(plc.get_prepared_expressions())))
     for k,v in prev.items():plc.set_prepared_value('PLC_PRG.'+k,str(v))
     plc.write_prepared_values()
   prior=a
   # Lichttest runs free in real time; this wait only gives the write one scan.
   se.system.delay(20)
   # The online read is not tied to the scan, so a torn string can still
   # come back now and then: read again before giving up.
   for attempt in range(5):
    state=str(plc.read_value('PLC_PRG.UnityState')).strip().strip("'").replace(',','.')
    values=state.split()
    if len(values)==len(fields):break
    se.system.delay(10)
   else:raise ValueError('Snapshot '+state)
   if not lt:tod=int(values[0])
   # UnityState is a STRING(255): a longer reply would be cut and fail above.
   longest=max(longest,len(state))
   writer.WriteLine(state)
   if count%30==0 or qa:note(str(count)+' '+state)
   count+=1
   last=time.time()
 finally:
  if client:client.Close()
  listener.Stop()
 note('Exchanges %d in %.1f s, player exit %d, longest reply %d of 255 characters'%(count,time.time()-started,proc.ExitCode,longest))
 if qa:
  assert count>5 and proc.ExitCode==0 and longest<255
  note('CLOSED LOOP PASS')
p=None
try:
 note('Loading '+name)
 file=os.path.join(tmp,name+'.project')
 shutil.copy(os.path.join(here,name+'.project'),file)
 p=se.projects.open(file,update_flags=se.VersionUpdateFlags.NoUpdates|se.VersionUpdateFlags.SilentMode)
 dev=p.find('Device',False)[0]
 dev.set_simulation_mode(True)
 if not dev.get_simulation_mode():raise RuntimeError('Simulation required')
 app=p.active_application
 snapshot(p)
 app.build()
 for cat in se.system.get_message_categories():
  for m in se.system.get_messages(cat):
   if 'error' in str(m).lower():note(str(m)[:180])
 with se.online.create_online_application(app) as plc:
  plc.timeout=15000
  plc.login(se.OnlineChangeOption.Never,False)
  try:
   plc.start()
   se.system.delay(900)
   loop(plc)
  finally:
   plc.stop()
   plc.logout()
except:
 note(traceback.format_exc())
 raise
finally:
 if p:p.close()
 log.close()
 shutil.rmtree(tmp,ignore_errors=True)
