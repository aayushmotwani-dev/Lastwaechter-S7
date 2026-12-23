# Live link between the CODESYS integrated simulation and the Unity player.
# Runs in the CODESYS script runtime (IronPython 2.7), started by
# ../Start-Live.cmd. The protocol is in README.md, section "Live link".
import scriptengine as se
import os, re, sys, shutil, tempfile, traceback, time
from System.Diagnostics import Process, ProcessStartInfo
from System.Net import IPAddress
from System.Net.Sockets import TcpListener
from System.IO import StreamReader, StreamWriter
from System.Text import UTF8Encoding

here = os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else __file__))
root = os.path.dirname(here)
testing = os.environ.get('TWIN_TEST', '') == '1'
log = open(os.path.join(here, 'closed-loop-test.log' if testing else 'live.log'), 'w')

START_TOD = 7 * 3600   # the live day starts at 07:00, when the base load is high
PLAYER_BASE_KW = 87.0  # base load the player adds by itself

# What the player gets back, in this order.
FIELDS = '''
    secOfDay Meters.GridP_kW IntervalFB.Pred_kW DQ_CompBlock DQ_HpSG1
    LW_Data.Wb1Set_A LW_Data.Wb2Set_A DQ_LampDim DQ_LampShed DQ_LampFault Meters.GridE_Wh
    LW_Data.Alarm.F01_MeterComm LW_Data.Alarm.F02_MeterRange LW_Data.Alarm.F03_MeterFrozen
    LW_Data.Alarm.F04_SubComm LW_Data.Alarm.F05_Wb1Comm LW_Data.Alarm.F06_Wb2Comm
    LW_Data.Alarm.F07_LimitExceeded LW_Data.Alarm.F08_NoReserve
    LW_Data.Alarm.F09_CompForcedOn LW_Data.Alarm.F10_ClockNotSet
    IntervalFB.Elapsed_s IntervalFB.Energy_kWh
    IntervalFB.Record.PAvg_kW IntervalFB.Record.Valid PlcMs'''.split()


def note(text):
    log.write(str(text) + '\n')
    log.flush()


def read_profile():
    """The base load over the day. It is read from sim/plant.py, so there is one
    source for it; plant.py is Python 3 and cannot be imported here."""
    text = open(os.path.join(root, 'sim', 'plant.py')).read()
    block = re.search(r'BASE_PROFILE = \[(.*?)\]', text, re.S).group(1)
    points = [(float(h), float(p)) for h, p in re.findall(r'\(([\d.]+),\s*([\d.]+)\)', block)]
    assert len(points) > 2
    return points


def base_kw(profile, tod):
    h = tod / 3600.0
    for (h0, p0), (h1, p1) in zip(profile, profile[1:]):
        if h0 <= h <= h1:
            return p0 + (p1 - p0) * (h - h0) / (h1 - h0)
    return profile[-1][1]


def add_snapshot(project):
    """Let the PLC build the whole reply in one scan. Single online reads
    would mix values from several scans."""
    pou = [o for o in project.find('PLC_PRG', True) if hasattr(o, 'textual_implementation')][0]
    pou.textual_declaration.replace(
        pou.textual_declaration.text + '\r\nVAR UnityState, UnityBuf : STRING(255); END_VAR\r\n')
    # Built in UnityBuf and copied once at the end, so an online read never
    # sees a half-built string.
    lines = ["UnityBuf := '';"]
    for name in FIELDS:
        if name == 'PlcMs':
            value = 'TO_STRING(TIME_TO_UDINT(TIME()))'
        elif name.startswith(('DQ_', 'LW_Data.Alarm')) or name.endswith('.Valid'):
            value = "SEL(" + name + ", '0', '1')"
        else:
            value = 'TO_STRING(' + name + ')'
        lines.append('UnityBuf := CONCAT(UnityBuf, ' + value + ');')
        if name != FIELDS[-1]:
            lines.append("UnityBuf := CONCAT(UnityBuf, ' ');")
    lines.append('UnityState := UnityBuf;')
    pou.textual_implementation.replace(
        pou.textual_implementation.text + '\r\n' + '\r\n'.join(lines))


def start_player(port):
    # LIVE_PLAYER replaces the Unity player, to test the link without Unity.
    exe = os.environ.get('LIVE_PLAYER') or os.path.join(root, 'LocalDemo', 'Lastwaechter.exe')
    args = '-livePort %d -screen-fullscreen 0 -logFile "%s"' % (port, os.path.join(here, 'live-player.log'))
    if testing:
        args += ' -testLoop'
    info = ProcessStartInfo(exe, args)
    info.UseShellExecute = False
    # The player would inherit a compatibility layer of the IDE (such as DPI
    # scaling). Windows then stretches its window and the text is blurred.
    if os.environ.get('__COMPAT_LAYER'):
        info.EnvironmentVariables.Remove('__COMPAT_LAYER')
    return Process.Start(info)


def read_state(plc):
    # The online read is not tied to the scan, so a torn string can still come
    # back now and then: read again before giving up.
    for attempt in range(5):
        state = str(plc.read_value('PLC_PRG.UnityState')).strip().strip("'").replace(',', '.')
        if len(state.split()) == len(FIELDS):
            return state
        se.system.delay(10)
    raise ValueError('Snapshot ' + state)


def loop(plc):
    written = {}
    profile = read_profile()
    tod = START_TOD
    energy_wh = None

    def put(name, value):
        # StepOnce is reset by the PLC, so it is written every time.
        if name == 'StepOnce' or written.get(name) != value:
            written[name] = value
            plc.set_prepared_value('PLC_PRG.' + name, str(value))

    def write():
        try:
            plc.write_prepared_values()
        except ValueError as e:
            # CODESYS sometimes drops an old reference in its prepared list
            # after a few minutes online. Prepare all values and write again.
            note('Write retried after: %s' % str(e).splitlines()[0])
            for name, value in written.items():
                plc.set_prepared_value('PLC_PRG.' + name, str(value))
            plc.write_prepared_values()

    listener = TcpListener(IPAddress.Loopback, 0)
    listener.Start()
    player = start_player(listener.LocalEndpoint.Port)
    note('Player PID %d, port %d' % (player.Id, listener.LocalEndpoint.Port))
    started = last = time.time()
    count = longest = 0
    client = None
    try:
        while not player.HasExited:
            if time.time() - last > 35:
                raise RuntimeError('No player heartbeat')
            if client is None:
                if not listener.Pending():
                    se.system.delay(15)
                    continue
                client = listener.AcceptTcpClient()
                client.NoDelay = True
                stream = client.GetStream()
                reader = StreamReader(stream, UTF8Encoding(False))
                writer = StreamWriter(stream, UTF8Encoding(False))
                writer.NewLine = '\n'
                writer.AutoFlush = True
                last = time.time()
                continue
            if not stream.DataAvailable:
                se.system.delay(2)
                continue
            line = reader.ReadLine()
            if line is None:
                break
            values = map(int, line.split())
            grid, comp, hp, wb1, wb2 = [w / 1000.0 for w in values[:5]]
            energy, dim, pressure_ok, meter_fault, limit, ack = values[5:11]
            if count == 0:
                put('secOfDay', START_TOD)
                put('ManualMeter', 'TRUE')
                put('PauseClock', 'TRUE')
                energy_wh = float(energy)
            # Replace the player's constant base load with the day profile. What
            # it adds on top (its "Extra load" button) stays.
            loads = comp + hp + wb1 + wb2
            extra = max(0.0, grid - loads - PLAYER_BASE_KW)
            grid = base_kw(profile, tod) + extra + loads
            energy_wh += grid / 3.6
            put('Meters.GridP_kW', '%.3f' % grid)
            put('Meters.CompP_kW', '%.3f' % comp)
            put('Meters.HpP_kW', '%.3f' % hp)
            put('Meters.Wb1P_kW', '%.3f' % wb1)
            put('Meters.Wb2P_kW', '%.3f' % wb2)
            put('Meters.GridE_Wh', int(energy_wh))
            put('Meters.MeterFault', 'TRUE' if meter_fault else 'FALSE')
            put('DI_14aDim', 'TRUE' if dim else 'FALSE')
            put('DI_CompPressOk', 'TRUE' if pressure_ok else 'FALSE')
            put('DI_BtnAck', 'TRUE' if ack else 'FALSE')
            put('LW_Data.Par.Limit_kW', limit)
            put('StepOnce', 'TRUE')
            write()
            se.system.delay(20)   # at least one 10 ms scan with the new inputs
            state = read_state(plc)
            tod = int(state.split()[0])
            writer.WriteLine(state)
            longest = max(longest, len(state))
            if testing or count % 30 == 0:
                note('%d %s' % (count, state))
            count += 1
            last = time.time()
    finally:
        if client:
            client.Close()
        listener.Stop()
    note('Exchanges %d in %.1f s, player exit %d, longest reply %d of 255 characters'
         % (count, time.time() - started, player.ExitCode, longest))
    if testing:
        assert count > 5 and player.ExitCode == 0 and longest < 255
        note('CLOSED LOOP PASS')


tmp = tempfile.mkdtemp(prefix='UnityPLC')
project = None
try:
    # Work on a copy, so the project in this folder stays as Build.cmd made it.
    path = os.path.join(tmp, 'Lastwaechter.project')
    shutil.copy(os.path.join(here, 'Lastwaechter.project'), path)
    project = se.projects.open(path, update_flags=se.VersionUpdateFlags.NoUpdates | se.VersionUpdateFlags.SilentMode)
    device = project.find('Device', False)[0]
    device.set_simulation_mode(True)
    if not device.get_simulation_mode():
        raise RuntimeError('Simulation required')
    app = project.active_application
    add_snapshot(project)
    app.build()
    for category in se.system.get_message_categories():
        for message in se.system.get_messages(category):
            if 'error' in str(message).lower():
                note(str(message)[:180])
    with se.online.create_online_application(app) as plc:
        plc.timeout = 15000
        plc.login(se.OnlineChangeOption.Never, False)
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
    if project:
        project.close()
    log.close()
    shutil.rmtree(tmp, ignore_errors=True)
