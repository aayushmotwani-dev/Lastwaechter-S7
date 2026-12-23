# -*- coding: utf-8 -*-
# The native operator panel (Application > OperatorPanel), drawn by build.py
# through the CODESYS visualization scripting API. Edit LAYOUT, then run
# Build.cmd. Runs in the CODESYS script runtime (IronPython 2.7).
#
# Look: ISA-101 style. Grey background, colour only
# for an alarm (red, with a white square) and a warning (yellow, with a black
# circle).
# Every state is also a word. The display texts come from src/PanelText.st.
import System, clr
clr.AddReference('System.Drawing')
from System.Drawing import Color, Font, FontStyle

BG = 0xDCDCDC       # screen background
FIELD = 0xF0F0F0    # value fields, text TEXT: 15.3:1
TEXT = 0x1A1A1A
HEAD = 0x3C3C3C     # header, text white: 11.0:1
WHITE = 0xFFFFFF
BUTTON = 0xC8C8C8   # buttons, text TEXT: 11.1:1
FRAME = 0x8C8C8C
RED = 0xC00000      # fault, text white: 6.5:1
YELLOW = 0xFFD200   # warning, text TEXT: 12.0:1

def box(x, y, w, h, text='', var=None, fill=FIELD, fg=TEXT, frame=FRAME, size=14, bold=False, align='LEFT', hide=None, edit=None, kind='Rectangle'):
    """A rectangle with a text. var fills the %s/%d/%f in text. hide: BOOL, TRUE hides it.
    edit: (dialog, min, max, title) makes a click open an input dialog for var."""
    return dict(kind=kind, x=x, y=y, w=w, h=h, text=text, var=var, fill=fill, fg=fg, frame=frame,
                size=size, bold=bold, align=align, hide=hide, edit=edit)

def label(x, y, w, h, text, size=14, bold=False, fg=TEXT):
    return box(x, y, w, h, text, fill=BG, frame=BG, size=size, bold=bold, fg=fg)

def mark(x, y, size, fill, kind, hide):
    """Alarm symbol, drawn as a shape: a STRING literal cannot hold symbol characters."""
    return box(x, y, size, size, fill=fill, frame=fill, hide=hide, kind=kind)

def toggle(x, y, w, h, text, var, state):
    """Two-state switch: each click flips var. The text shows the state word from state.
    Drawn as a framed rectangle: a toggled Button takes the pressed look of the visu
    style (turquoise text on grey), which cannot be set per element."""
    d = box(x, y, w, h, text, state, fill=BUTTON, frame=TEXT, align='HCENTER')
    d['toggle'] = var
    return d

def push(x, y, w, h, text, var):
    """Momentary push button: var is TRUE while the button is pressed."""
    return dict(kind='Button', x=x, y=y, w=w, h=h, text=text, tap=var, size=14, bold=True)

P = 'PLC_PRG.'
T = 'PanelText.'
ALARMS = [  # code, text, colour when active (None: information, no colour)
    ('F01', 'Grid meter does not answer', RED),
    ('F02', 'Grid power implausible', RED),
    ('F03', 'Grid meter frozen', RED),
    ('F04', 'Sub-meter does not answer', RED),
    ('F05', 'Wallbox 1 not under control', RED),
    ('F06', 'Wallbox 2 not under control', RED),
    ('F07', '15-min limit exceeded', RED),
    ('F08', 'No reserve', YELLOW),
    ('F09', 'Compressor forced on', None),
    ('F10', 'PLC clock not set', RED),
    ('M01', u'\u00a714a dimming active', None),
]

def alarm_row(k, y):
    code, text, colour = ALARMS[k - 1]
    hide = T + 'hideAlarm[%d]' % k
    rows = [box(510, y, 480, 24, ' %s  %s' % (code, text), size=12)]
    if colour is None:
        rows.append(box(510, y, 480, 24, ' %s  %s:  ACTIVE' % (code, text), size=12, bold=True, frame=HEAD, hide=hide))
    else:
        rows.append(box(510, y, 480, 24, '        %s  %s:  ACTIVE' % (code, text), fill=colour, frame=TEXT if colour == YELLOW else colour,
                        fg=WHITE if colour == RED else TEXT, size=12, bold=True, hide=hide))
        rows.append(mark(518, y + 5, 14, WHITE if colour == RED else TEXT, 'Rectangle' if colour == RED else 'Ellipse', hide))
    return rows

def load_row(k, y):
    hide = T + 'hideNoComm[%d]' % k
    return [
        box(510, y, 130, 30, ' %s', P + 'LW_Data.Loads[%d].Name' % k),
        box(640, y, 190, 30, ' %s', T + 'loadState[%d]' % k),
        box(640, y, 190, 30, '        NO CONTROL', fill=RED, frame=RED, fg=WHITE, bold=True, hide=hide),
        mark(648, y + 7, 16, WHITE, 'Rectangle', hide),
        box(830, y, 80, 30, '%.1f kW ', P + 'LW_Data.Loads[%d].PAct_kW' % k, align='RIGHT'),
        box(910, y, 80, 30, ' %s', T + 'loadTime[%d]' % k),
    ]

LAYOUT = [
    box(0, 0, 1000, 760, fill=BG, frame=BG),
    box(0, 0, 520, 50, ' Lastwaechter S7   Peak load manager, simulation', fill=HEAD, frame=HEAD, fg=WHITE, size=16, bold=True),
    box(520, 0, 240, 50, 'Mode %s ', T + 'modeText', fill=HEAD, frame=HEAD, fg=WHITE, size=16, bold=True, align='RIGHT'),
    box(760, 0, 240, 50, 'Time %s ', T + 'timeText', fill=HEAD, frame=HEAD, fg=WHITE, size=16, bold=True, align='RIGHT'),

    label(10, 60, 90, 36, 'Alarm', bold=True),
    box(100, 60, 890, 36, ' %s', T + 'alarmText'),
    box(100, 60, 890, 36, '         ALARM  %s', T + 'alarmText', fill=RED, frame=RED, fg=WHITE, bold=True, hide=T + 'hideRed'),
    mark(112, 70, 16, WHITE, 'Rectangle', T + 'hideRed'),
    box(100, 60, 890, 36, '         WARNING  %s', T + 'alarmText', fill=YELLOW, frame=TEXT, bold=True, hide=T + 'hideYellow'),
    mark(112, 70, 16, TEXT, 'Ellipse', T + 'hideYellow'),
    label(10, 100, 90, 40, 'Next step', bold=True),
    box(100, 100, 890, 40, ' %s', T + 'nextText', fill=WHITE, frame=HEAD, size=16, bold=True),

    label(10, 150, 480, 28, '15-minute average (quarter hour)', bold=True),
    label(10, 182, 200, 44, 'Forecast'),
    box(210, 182, 120, 44, '%.1f kW ', P + 'IntervalFB.Pred_kW', size=20, bold=True, align='RIGHT'),
    box(340, 182, 150, 44, ' %s', T + 'limitText'),
    box(340, 182, 150, 44, '        ABOVE LIMIT', fill=YELLOW, frame=TEXT, bold=True, hide=T + 'hideAbove'),
    # While the grid meter is faulted the forecast and grid power are not valid: cover them.
    box(210, 182, 280, 44, ' --   meter fault, no forecast', bold=True, hide=T + 'hideFallback'),
    mark(348, 196, 16, TEXT, 'Ellipse', T + 'hideAbove'),
    label(10, 232, 200, 30, 'Target'),
    box(210, 232, 120, 30, '%.1f kW ', P + 'ShedFB.Target_kW', align='RIGHT'),
    label(340, 232, 150, 30, ' limit minus margin', size=12),
    label(10, 266, 200, 30, 'Peak limit'),
    box(210, 266, 120, 30, '%.1f kW ', P + 'LW_Data.Par.Limit_kW', frame=HEAD, align='RIGHT',
        edit=('Default', '50', '400', "'Peak limit in kW (50 to 400)'")),
    label(340, 266, 150, 30, ' click to change', size=12),
    label(10, 300, 200, 30, 'Grid power now'),
    box(210, 300, 120, 30, '%.1f kW ', P + 'Meters.GridP_kW', align='RIGHT'),
    box(210, 300, 280, 30, ' --   meter fault', hide=T + 'hideFallback'),
    label(10, 334, 200, 30, 'Power to take off'),
    box(210, 334, 120, 30, '%.1f kW ', P + 'ShedFB.Need_kW', align='RIGHT'),
    label(340, 334, 150, 30, ' negative: room', size=12),
    box(210, 334, 280, 30, ' --   meter fault', hide=T + 'hideFallback'),
    box(210, 334, 280, 30, ' Meter fault: shed one by one', hide=T + 'hideShedAll'),
    label(10, 368, 200, 30, 'Time in quarter hour'),
    box(210, 368, 120, 30, '%d of 900 s ', P + 'IntervalFB.Elapsed_s', align='RIGHT'),
    label(10, 402, 200, 30, 'Last quarter hour'),
    box(210, 402, 120, 30, '%.1f kW ', T + 'lastAvg', align='RIGHT'),
    box(340, 402, 150, 30, ' %s', T + 'validText'),
    label(10, 436, 200, 30, 'Shed actions'),
    box(210, 436, 120, 30, '%d ', P + 'ShedFB.ShedCount', align='RIGHT'),

    label(10, 478, 480, 28, 'Controls (click a switch or field to change it)', bold=True),
    toggle(10, 508, 235, 40, u'\u00a714a dimming signal: %s', P + 'DI_14aDim', T + 'dimText'),
    toggle(255, 508, 235, 40, 'Air pressure: %s', P + 'DI_CompPressOk', T + 'pressText'),
    push(10, 556, 235, 40, 'Acknowledge F07', P + 'DI_BtnAck'),
    box(255, 556, 235, 40, ' Base load  %.1f kW', P + 'Base_kW', frame=HEAD,
        edit=('Default', '0', '300', "'Base load of the plant in kW (0 to 300)'")),
    label(10, 604, 480, 26, 'Fault simulation', bold=True),
    toggle(10, 632, 235, 40, 'Grid meter fault (F01): %s', P + 'Meters.MeterFault', T + 'meterText'),
    toggle(255, 632, 235, 40, 'Freeze meter (F03): %s', P + 'FreezeMeter', T + 'freezeText'),
    toggle(10, 678, 235, 40, 'Wallbox 1 fault (F05): %s', P + 'Meters.Wb1Fault', T + 'wb1Text'),
    toggle(255, 678, 235, 40, 'Wallbox 2 fault (F06): %s', P + 'Meters.Wb2Fault', T + 'wb2Text'),

    label(510, 150, 480, 28, 'Loads (shed order: 1 is shed first)', bold=True),
    label(510, 180, 130, 24, ' Load', size=12),
    label(640, 180, 190, 24, ' State', size=12),
    label(830, 180, 80, 24, 'Power ', size=12),
    label(910, 180, 80, 24, ' In state', size=12),
] + load_row(1, 206) + load_row(2, 240) + load_row(3, 274) + load_row(4, 308) + [
    box(510, 346, 235, 30, ' Wallbox 1 current set  %d A', P + 'LW_Data.Wb1Set_A'),
    box(755, 346, 235, 30, ' Wallbox 2 current set  %d A', P + 'LW_Data.Wb2Set_A'),
    label(510, 388, 480, 26, 'Alarms (F01 to F10, M01)', bold=True),
] + sum([alarm_row(k, 416 + (k - 1) * 26) for k in range(1, 12)], []) + [
    toggle(510, 710, 235, 40, 'Simulated clock: %s', P + 'PauseClock', T + 'clockText'),
]

# ---- drawing -----------------------------------------------------------------

def _color(v):
    return Color.FromArgb(255, (v >> 16) & 255, (v >> 8) & 255, v & 255)

def _font(size, bold, fg):
    cfv = None
    for a in System.AppDomain.CurrentDomain.GetAssemblies():
        cfv = cfv or a.GetType('_3S.CoDeSys.PropertyView.ColorFontView')
    f = System.Activator.CreateInstance(cfv, System.Array[System.Object]([_color(fg), Font('Arial', float(size), FontStyle.Bold if bold else FontStyle.Regular)]))
    f.FontName = 'Arial'   # stays empty otherwise, and the visu code generation fails on it
    return f

def _paths(e):
    # The API takes the property path as shown in the IDE, in the IDE language.
    # Map the language neutral member ids to those paths. Tap and Toggle are
    # found by their children, since their own ids are translated.
    m = {}
    def walk(n, parent):
        ids = [n.GetChild(i).Id for i in range(n.ChildCount)]
        key = 'Tap' if 'bTapFalse' in ids else 'Toggle' if 'bToggleOnCapturedUp' in ids else n.Id
        m[parent + '/' + key if parent in ('Tap', 'Toggle') else key] = n.Path
        for i in range(n.ChildCount):
            walk(n.GetChild(i), key)
    walk(e.ReadOnlyElement.GetPropertyRootNode(), '')
    return m

def make(app, layout=LAYOUT, name='OperatorPanel'):
    asm = [a for a in System.AppDomain.CurrentDomain.GetAssemblies() if a.GetName().Name == 'ScriptDriverVisualization.plugin'][0]
    ns = '_3S.CoDeSys.ScriptDriverVisualization.VisualObject.'
    kinds, events = asm.GetType(ns + 'VisualElementType'), asm.GetType(ns + 'InputActionEventType')
    v = app.create_visualobject(name)
    v.begin_modify()
    try:
        for it in layout:
            e = v.visual_element_list.add_element(System.Enum.Parse(kinds, it['kind']))
            m = _paths(e)
            def put(key, value):
                e.set_property(m[key], value)
            put('m_StaticPosition.iX', it['x'])
            put('m_StaticPosition.iY', it['y'])
            put('m_StaticPosition.iWidth', it['w'])
            put('m_StaticPosition.iHeight', it['h'])
            put('m_StaticTexts.pstText', it['text'])
            if it.get('var'):
                put('m_pTextChanges..pVarText', it['var'])
            if it['kind'] != 'Button':
                put('m_StaticColors.NormalColors.dwFillColor', _color(it['fill']))
                put('m_StaticColors.NormalColors.dwFrameColor', _color(it['frame']))
                put('m_pStaticTextProperties..HorizontalAlignment', it['align'])
                put('m_pStaticTextProperties..Font', _font(it['size'], it['bold'], it['fg']))
            else:
                put('m_StaticColors.dwNormalColor', _color(BUTTON))
                put('m_pStaticTextProperties..Font', _font(it['size'], it['bold'], TEXT))
            if it.get('hide'):
                put('m_pStateVariables..State.bInvisible', it['hide'])
            if it.get('tap'):
                put('Tap/pVariable', it['tap'])
            if it.get('toggle'):
                put('Toggle/pVariable', it['toggle'])
                # A switched-on rectangle is drawn in its alarm colours (pink, red frame).
                # Keep the same neutral look: the text names the state.
                if it['kind'] != 'Button':
                    put('m_StaticColors.AlarmColors.dwFillColor', _color(it['fill']))
                    put('m_StaticColors.AlarmColors.dwFrameColor', _color(it['frame']))
            if it.get('edit'):
                dialog, lo, hi, title = it['edit']
                f = v.input_action_factory
                e.add_input_action(f.create_write_variable('', dialog, lo, hi, title, False, True),
                                   System.Enum.Parse(events, 'OnMouseClick'))
    finally:
        v.end_modify()
    return len(layout)
