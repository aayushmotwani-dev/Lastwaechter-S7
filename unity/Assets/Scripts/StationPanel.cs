using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;

// Operator panel in the style of HMI-Style.md and the Sortierband twin
// (CellTwin.cs): grey, dark text, colour only for abnormal states and always
// with a word or symbol. All text and background pairs pass WCAG AA (4.5:1);
// the lowest is dim text #4A4A4A on #C8C8C8, 6.5:1.
//
// Buttons: grey is an action. In a row of choices the current one is dark
// with white text. The suggested next action has a dark frame and starts
// with a triangle, and the PLANT INPUTS group names it in words.
// Mode, alarms and the quarter hour have fixed heights (the alarm list
// scrolls inside its own box), so a button below never moves when an alarm
// comes or goes.
public partial class Station
{
    public const float PanelWidth = 390f;   // at UI scale 1; the panel and its 10 px margin

    static readonly Color Ink = Hex(0x1A1A1A), Dim = Hex(0x4A4A4A), PanelGrey = Hex(0xDCDCDC),
        Group = Hex(0xC8C8C8), ButtonGrey = Hex(0xB4B4B4), Hover = Hex(0xE8E8E8),
        Selected = Hex(0x505050), Alarm = Hex(0xB00020), Warning = Hex(0xF2C200), Info = Hex(0x7FD8E6);

    [NonSerialized] GUIStyle sPanel, sGroup, sTitle, sHead, sText, sDim, sButton, sSelected, sNext, sAlarm, sWarning, sInfo,
        sMono, sMonoWarn, sBig, sBigWarn;
    [NonSerialized] float styleUi;
    Vector2 scroll, alarmScroll;

    // UI scale: the panel grows with the window height, so the text stays
    // readable on a high-DPI screen, but never takes more than 42 % of the width.
    public static float UiScale(int width, int height) =>
        Mathf.Clamp(Mathf.Min(height / 760f, width * 0.42f / PanelWidth), 1f, 3f);

    float Ui => UiScale(Screen.width, Screen.height);
    float S(float px) => Mathf.Round(px * styleUi);
    float PanelPixels => Mathf.Round(PanelWidth * Ui);

    static Color Hex(int rgb) => new Color(((rgb >> 16) & 255) / 255f, ((rgb >> 8) & 255) / 255f, (rgb & 255) / 255f);

    static readonly Dictionary<Color, Texture2D> fills = new Dictionary<Color, Texture2D>();

    static Texture2D Fill(Color c)
    {
        if (fills.TryGetValue(c, out var t) && t) return t;
        t = new Texture2D(1, 1) { hideFlags = HideFlags.HideAndDontSave };
        t.SetPixel(0, 0, c);
        t.Apply();
        return fills[c] = t;
    }

    // A button face with a dark frame of b pixels, drawn nine-sliced.
    static Texture2D Framed(Color inside, int b)
    {
        int n = 2 * b + 2;
        var t = new Texture2D(n, n) { hideFlags = HideFlags.HideAndDontSave, filterMode = FilterMode.Point };
        for (int x = 0; x < n; x++)
            for (int y = 0; y < n; y++)
                t.SetPixel(x, y, x < b || y < b || x >= n - b || y >= n - b ? Ink : inside);
        t.Apply();
        return t;
    }

    GUIStyle Label(Color bg, Color fg, int size, FontStyle font = FontStyle.Normal, bool wrap = true)
    {
        var s = new GUIStyle(GUI.skin.label) { fontSize = (int)S(size), fontStyle = font, wordWrap = wrap,
                                               padding = new RectOffset((int)S(7), (int)S(7), (int)S(3), (int)S(3)) };
        s.normal.background = Fill(bg);
        s.normal.textColor = fg;
        return s;
    }

    void MakeStyles()
    {
        if (sPanel != null && styleUi == Ui) return;
        styleUi = Ui;
        var consolas = Font.CreateDynamicFontFromOSFont("Consolas", (int)S(14));
        sPanel = new GUIStyle { normal = { background = Fill(PanelGrey) }, padding = new RectOffset((int)S(8), (int)S(8), (int)S(8), (int)S(8)) };
        sGroup = new GUIStyle { normal = { background = Fill(Group) }, padding = new RectOffset((int)S(6), (int)S(6), (int)S(4), (int)S(6)),
                                margin = new RectOffset(0, 0, (int)S(4), (int)S(4)) };
        sTitle = Label(PanelGrey, Ink, 17, FontStyle.Bold, false);
        sHead = Label(Group, Ink, 13, FontStyle.Bold, false);
        sText = Label(Group, Ink, 15);
        sDim = Label(Group, Dim, 13, FontStyle.Normal, false);
        sAlarm = Label(Alarm, Color.white, 15, FontStyle.Bold);
        sWarning = Label(Warning, Ink, 15, FontStyle.Bold);
        sInfo = Label(Info, Ink, 15);
        sMono = Label(Group, Ink, 14, FontStyle.Normal, false);
        sMono.font = consolas;
        sMono.padding = new RectOffset((int)S(7), (int)S(7), (int)S(1), (int)S(1));
        sMonoWarn = new GUIStyle(sMono) { fontStyle = FontStyle.Bold };
        sMonoWarn.normal.background = Fill(Warning);
        sBig = Label(Group, Ink, 24, FontStyle.Bold, false);
        sBig.font = consolas;
        sBigWarn = new GUIStyle(sBig);
        sBigWarn.normal.background = Fill(Warning);
        sButton = new GUIStyle(GUI.skin.button) { fontSize = (int)S(14), wordWrap = true, fixedHeight = S(34),
                                                  margin = new RectOffset((int)S(2), (int)S(2), (int)S(2), (int)S(2)) };
        sButton.normal.background = Fill(ButtonGrey);
        sButton.hover.background = sButton.focused.background = Fill(Hover);
        // "on" is the selected tab of the view bar: dark, as a selected choice.
        sButton.active.background = sButton.onNormal.background = sButton.onHover.background = sButton.onActive.background = Fill(Selected);
        sButton.normal.textColor = sButton.hover.textColor = sButton.focused.textColor = Ink;
        sButton.active.textColor = sButton.onNormal.textColor = sButton.onHover.textColor = sButton.onActive.textColor = Color.white;
        sSelected = new GUIStyle(sButton) { fontStyle = FontStyle.Bold };
        sSelected.normal.background = sSelected.hover.background = Fill(Selected);
        sSelected.normal.textColor = sSelected.hover.textColor = Color.white;
        int b = Mathf.Max(2, (int)S(3));
        sNext = new GUIStyle(sButton) { fontStyle = FontStyle.Bold, border = new RectOffset(b, b, b, b) };
        sNext.normal.background = Framed(ButtonGrey, b);
        sNext.hover.background = Framed(Hover, b);
        // Scroll bars and the time slider grow with the text.
        var skin = GUI.skin;
        skin.verticalScrollbar.fixedWidth = skin.verticalScrollbarThumb.fixedWidth = S(14);
        skin.horizontalSlider.fixedHeight = S(12);
        skin.horizontalSliderThumb.fixedWidth = skin.horizontalSliderThumb.fixedHeight = S(18);
    }

    // One row of choices: the label, then the options; the current one is dark.
    int Choice(string label, int current, params string[] options)
    {
        GUILayout.BeginHorizontal();
        GUILayout.Label(label, sText, GUILayout.Width(S(112)), GUILayout.Height(S(34)));
        for (int i = 0; i < options.Length; i++)
            if (GUILayout.Button(options[i], i == current ? sSelected : sButton)) current = i;
        GUILayout.EndHorizontal();
        return current;
    }

    // An action button; the suggested one is framed and starts with a triangle.
    bool Act(string text, bool suggested) => GUILayout.Button((suggested ? "\u25B6 " : "") + text, suggested ? sNext : sButton);

    void OnGUI()
    {
        if (run == null) return;
        MakeStyles();
        var f = live ? current : Row;
        GUILayout.BeginArea(new Rect(S(10), S(10), PanelPixels - S(10), Screen.height - S(20)), sPanel);
        GUILayout.Label("LASTWAECHTER TWIN", sTitle);
        scroll = GUILayout.BeginScrollView(scroll, false, false, GUIStyle.none, GUI.skin.verticalScrollbar);
        GUILayout.BeginVertical(GUILayout.Width(PanelPixels - S(46)));
        ModeGroup();
        FaultGroup(f);
        QuarterGroup(f);
        if (live) ControlsGroup();
        LoadsGroup(f);
        GUILayout.EndVertical();
        GUILayout.EndScrollView();
        GUILayout.EndArea();
        float x = PanelPixels + S(5);
        if (Screen.width - x >= S(460)) view = GUI.Toolbar(new Rect(x + S(10), S(14), S(440), S(34)), view, views, sButton);
        if (!live) Timeline();
    }

    void ModeGroup()
    {
        GUILayout.BeginVertical(sGroup);
        if (live)
        {
            if (linkLost) GUILayout.Label("\u25CB LINK LOST  no answer for " + (Time.realtimeSinceStartup - last).ToString("0") + " s", sWarning, GUILayout.Height(S(28)));
            else GUILayout.Label("\u25CF Connected to the CODESYS simulation", sText, GUILayout.Height(S(28)));
            GUILayout.Label("Desktop simulation, not a Siemens PLC.", sDim);
            // One exchange is one PLC second, so the PLC clock runs faster than a wall clock.
            GUILayout.Label(cycles > 5 ? $"Time runs about {ClockRate:0}x faster than real time:" : "Time runs faster than real time:", sDim);
            GUILayout.Label($"one exchange is one PLC second ({cycles} so far).", sDim);
        }
        else
        {
            GUILayout.Label("\u25CF REPLAY  Python model day", sText, GUILayout.Height(S(28)));
            GUILayout.Label("Recorded from sim/plant.py, one row every 10 s.", sDim);
            GUILayout.BeginHorizontal();
            for (int j = 0; j < Scenarios.Length; j++) if (GUILayout.Button(Scenarios[j], j == scenario ? sSelected : sButton)) LoadScenario(j);
            GUILayout.EndHorizontal();
        }
        GUILayout.EndVertical();
    }

    // ---------------------------------------------------------------- alarms

    public enum AlarmClass { Alarm, Warning, Info }

    // Codes, classes and texts of docs/05-hmi.md, section 9. Bit k-1 is F0k.
    static readonly (AlarmClass cls, string text)[] AlarmTexts =
    {
        (AlarmClass.Alarm, "F01 Grid meter does not answer"), (AlarmClass.Alarm, "F02 Grid power implausible"),
        (AlarmClass.Alarm, "F03 Grid meter frozen"), (AlarmClass.Alarm, "F04 Sub-meter does not answer"),
        (AlarmClass.Alarm, "F05 Wallbox 1 not under control"), (AlarmClass.Alarm, "F06 Wallbox 2 not under control"),
        (AlarmClass.Alarm, "F07 15-min limit exceeded"), (AlarmClass.Warning, "F08 No reserve"),
        (AlarmClass.Info, "F09 Compressor forced on"), (AlarmClass.Alarm, "F10 PLC clock not set"),
    };

    public const int F07Bit = 1 << 6, F09Bit = 1 << 8, MeterFaultBits = 0b111;   // F01 to F03: the grid meter value is not valid
    public const float PressureMinBar = 6.0f;   // the pressure switch closes at 6.0 bar (sim/plant.py pressure_ok)

    public static bool MeterInvalid(int bits) => (bits & MeterFaultBits) != 0;

    // Active alarms, in code order; alarms (red) before warnings and infos.
    public static List<(AlarmClass cls, string text)> AlarmLines(int bits) =>
        Enumerable.Range(0, AlarmTexts.Length).Where(i => (bits & (1 << i)) != 0).Select(i => AlarmTexts[i])
            .OrderBy(a => a.cls).ToList();

    // Why F09 is still on after the leak is stopped: the compressor runs until the switch closes again.
    public static string F09Reason(float pressure) =>
        $"Air {pressure.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture)} bar; F09 clears at {PressureMinBar.ToString("0.0", System.Globalization.CultureInfo.InvariantCulture)} bar, when the pressure switch closes.";

    // Live: the alarm bits of the PLC. Replay: the model day knows only F09.
    int AlarmBits(Frame f) => live ? plcAlarms : f.forceComp > 0 ? F09Bit : 0;

    // Fixed height with its own scroll, so the controls below never move.
    void FaultGroup(Frame f)
    {
        int bits = AlarmBits(f);
        GUILayout.BeginVertical(sGroup);
        GUILayout.Label("ALARMS AND MESSAGES", sHead);
        alarmScroll = GUILayout.BeginScrollView(alarmScroll, false, false, GUIStyle.none, GUI.skin.verticalScrollbar, GUILayout.Height(S(96)));
        int shown = 0;
        foreach (var (cls, text) in AlarmLines(bits))
        {
            if (cls == AlarmClass.Alarm) GUILayout.Label("\u25B2 " + text, sAlarm);
            else if (cls == AlarmClass.Warning) GUILayout.Label(Warn + text, sWarning);
            else GUILayout.Label("\u25A0 " + text + (text.StartsWith("F09") ? ". " + F09Reason(f.pressure) : ""), sInfo);
            shown++;
        }
        if (LampDim(f)) { GUILayout.Label("\u25A0 M01 \u00A714a dimming active", sInfo); shown++; }
        if (!MeterInvalid(bits) && f.pred > f.limit) { GUILayout.Label(Warn + "Forecast above the limit", sWarning); shown++; }
        if (LampShed(f)) { GUILayout.Label(Warn + "Load shed", sWarning); shown++; }
        if (shown == 0) GUILayout.Label("\u25CB No abnormal state", sText);
        GUILayout.EndScrollView();
        GUILayout.EndVertical();
    }

    // ---------------------------------------------------------------- quarter hour

    // Values the PLC holds while the grid meter is faulty are shown as "--".
    public static string Value(float v, bool valid, string format = "0.0") =>
        !valid || float.IsNaN(v) ? "--" : v.ToString(format, System.Globalization.CultureInfo.InvariantCulture);

    void QuarterGroup(Frame f)
    {
        bool ok = !MeterInvalid(AlarmBits(f));
        GUILayout.BeginVertical(sGroup);
        int q = (int)f.t / 900 * 900;
        GUILayout.Label($"QUARTER HOUR  {Clock(q).Substring(0, 5)} to {Clock(q + 900).Substring(0, 5)}", sHead);
        bool over = ok && f.pred > f.limit;
        GUILayout.Label((over ? Warn : "") + $"Forecast {Value(f.pred, ok),6} kW", over ? sBigWarn : sBig);
        GUILayout.Label($"Limit    {f.limit,6:0.0} kW   reserve {Value(f.limit - f.pred, ok)} kW", sMono);
        GUILayout.Label($"Average  {Value(f.avg, ok, "0.00"),6} kW   {((int)f.t - q) / 60}:{((int)f.t - q) % 60:00} of 15:00", sMono);
        GUILayout.Label($"Peak today {(float.IsNaN(f.peak) ? "none closed yet" : Value(f.peak, true, "0.00") + " kW")}", sMono);
        GUILayout.Label(live ? "  highest valid quarter, kept by the twin" : "  highest closed quarter so far", sDim);
        GUILayout.Label(ok ? $"Grid power now {Value(f.grid, true, "0.00")} kW   clock {Clock(f.t)}" : $"Grid power now --  meter fault   clock {Clock(f.t)}", sDim);
        GUILayout.EndVertical();
    }

    void LoadsGroup(Frame f)
    {
        GUILayout.BeginVertical(sGroup);
        GUILayout.Label("LOADS  (order of shedding: wallbox 2 first)", sHead);
        Load("Compressor", f.comp, CompState(f));
        GUILayout.Label($"   air {f.pressure:0.00} bar", sDim);
        Load("Heat pump", f.hp, HpState(f));
        Load("Wallbox 1", f.wb1, WbState(f, 0));
        Load("Wallbox 2", f.wb2, WbState(f, 1));
        GUILayout.Label("A load drops one second after its flag.", sDim);
        GUILayout.EndVertical();
    }

    void Load(string name, float kw, string state)
    {
        bool bad = Abnormal(state);
        GUILayout.Label($"{name,-11}{kw,6:0.0} kW", bad ? sMonoWarn : sMono);
        GUILayout.Label("   " + state, bad ? sMonoWarn : sMono);
    }

    static readonly float[] Speeds = { 30, 60, 300, 1200 };

    void Timeline()
    {
        float x = PanelPixels + S(5), w = Screen.width - x - S(10);
        GUILayout.BeginArea(new Rect(x, Screen.height - S(58), w, S(48)), sPanel);
        GUILayout.BeginHorizontal();
        if (GUILayout.Button(paused ? "Play" : "Pause", sButton, GUILayout.Width(S(80)))) paused = !paused;
        if (GUILayout.Button(speed + "x", sButton, GUILayout.Width(S(70))))
            speed = Speeds[(Array.IndexOf(Speeds, speed) + 1) % Speeds.Length];
        GUILayout.Space(S(8));
        GUILayout.BeginVertical();
        GUILayout.Space(S(10));
        float next = GUILayout.HorizontalSlider(cursor, 0, run.Length - 1, GUILayout.ExpandWidth(true));
        GUILayout.EndVertical();
        if (Mathf.Abs(next - cursor) > 0.5f) { cursor = next; pose = Settled(Row); }
        GUILayout.Label(Clock(Row.t), sMono, GUILayout.Width(S(90)));
        GUILayout.EndHorizontal();
        GUILayout.EndArea();
    }

    // ---------------------------------------------------------------- window

    // Windowed, centred and sized to the screen's work area, unless the
    // command line gives a size (the checks use fixed sizes).
    static IEnumerator FitWindow()
    {
        if (Application.isEditor || Environment.GetCommandLineArgs().Contains("-screen-width")) yield break;
        var d = Screen.mainWindowDisplayInfo;
        var a = d.workArea;
        if (a.width <= 0 || a.height <= 0) yield break;
        int w = (int)(a.width * 0.9f), h = (int)(a.height * 0.85f);
        Screen.SetResolution(w, h, FullScreenMode.Windowed);
        yield return null;
        yield return Screen.MoveMainWindowTo(d, new Vector2Int(a.x + (a.width - w) / 2, a.y + (a.height - h) / 2));
    }
}
