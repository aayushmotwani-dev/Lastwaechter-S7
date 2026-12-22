using UnityEngine;

// Operator panel in the style of HMI-Style.md and the Sortierband twin
// (CellTwin.cs): grey, dark text, colour only for abnormal states and always
// with a word or symbol. All text and background pairs pass WCAG AA (4.5:1);
// the lowest is dim text #4A4A4A on #C8C8C8, 6.5:1.
public partial class Station
{
    public const float PanelWidth = 350f;   // 340 px panel and its 10 px margin, as in CellTwin

    static readonly Color Ink = Hex(0x1A1A1A), Dim = Hex(0x4A4A4A), PanelGrey = Hex(0xDCDCDC),
        Group = Hex(0xC8C8C8), ButtonGrey = Hex(0xB4B4B4), Hover = Hex(0xE8E8E8),
        Selected = Hex(0x505050), Alarm = Hex(0xB00020), Warning = Hex(0xF2C200);

    [System.NonSerialized] GUIStyle sPanel, sGroup, sTitle, sHead, sText, sDim, sButton, sSelected, sAlarm, sWarning, sMono, sMonoWarn, sBig, sBigWarn;
    Vector2 scroll;

    static Color Hex(int rgb) => new Color(((rgb >> 16) & 255) / 255f, ((rgb >> 8) & 255) / 255f, (rgb & 255) / 255f);

    static Texture2D Fill(Color c)
    {
        var t = new Texture2D(1, 1) { hideFlags = HideFlags.HideAndDontSave };
        t.SetPixel(0, 0, c);
        t.Apply();
        return t;
    }

    static GUIStyle Label(Color bg, Color fg, int size = 13, FontStyle font = FontStyle.Normal)
    {
        var s = new GUIStyle(GUI.skin.label) { fontSize = size, fontStyle = font, wordWrap = true, padding = new RectOffset(6, 6, 3, 3) };
        s.normal.background = Fill(bg);
        s.normal.textColor = fg;
        return s;
    }

    void MakeStyles()
    {
        if (sPanel != null) return;
        var consolas = Font.CreateDynamicFontFromOSFont("Consolas", 12);
        sPanel = new GUIStyle { normal = { background = Fill(PanelGrey) }, padding = new RectOffset(8, 8, 8, 8) };
        sGroup = new GUIStyle { normal = { background = Fill(Group) }, padding = new RectOffset(6, 6, 4, 6), margin = new RectOffset(0, 0, 4, 4) };
        sTitle = Label(PanelGrey, Ink, 15, FontStyle.Bold);
        sHead = Label(Group, Ink, 12, FontStyle.Bold);
        sText = Label(Group, Ink);
        sDim = Label(Group, Dim, 12);
        sAlarm = Label(Alarm, Color.white, 13, FontStyle.Bold);
        sWarning = Label(Warning, Ink, 13, FontStyle.Bold);
        sMono = Label(Group, Ink, 12);
        sMono.font = consolas;
        sMono.padding = new RectOffset(6, 6, 1, 1);
        sMono.wordWrap = false;
        sMonoWarn = new GUIStyle(sMono) { fontStyle = FontStyle.Bold };
        sMonoWarn.normal.background = Fill(Warning);
        sBig = Label(Group, Ink, 22, FontStyle.Bold);
        sBig.font = consolas;
        sBigWarn = new GUIStyle(sBig);
        sBigWarn.normal.background = Fill(Warning);
        sButton = new GUIStyle(GUI.skin.button) { fontSize = 12, wordWrap = true };
        sButton.normal.background = Fill(ButtonGrey);
        sButton.hover.background = sButton.focused.background = Fill(Hover);
        sButton.active.background = sButton.onNormal.background = sButton.onHover.background = Fill(Selected);
        sButton.normal.textColor = sButton.hover.textColor = sButton.focused.textColor = Ink;
        sButton.active.textColor = sButton.onNormal.textColor = sButton.onHover.textColor = Color.white;
        sSelected = new GUIStyle(sButton) { fontStyle = FontStyle.Bold };
        sSelected.normal.background = sSelected.hover.background = Fill(Selected);
        sSelected.normal.textColor = sSelected.hover.textColor = Color.white;
    }

    bool Pick(bool selected, string text) => GUILayout.Button(text, selected ? sSelected : sButton);

    static string Kw(float v) => float.IsNaN(v) ? "(not read)" : v.ToString("0.00") + " kW";

    void OnGUI()
    {
        if (run == null) return;
        MakeStyles();
        var f = live ? current : Row;
        GUILayout.BeginArea(new Rect(10, 10, PanelWidth - 10, Screen.height - 20), sPanel);
        GUILayout.Label("LASTWAECHTER TWIN", sTitle);
        ModeGroup();
        scroll = GUILayout.BeginScrollView(scroll, false, false, GUIStyle.none, GUI.skin.verticalScrollbar);
        GUILayout.BeginVertical(GUILayout.Width(PanelWidth - 40));
        FaultGroup(f);
        QuarterGroup(f);
        LoadsGroup(f);
        if (live && !verify) ControlsGroup();
        GUILayout.EndVertical();
        GUILayout.EndScrollView();
        GUILayout.EndArea();
        if (Screen.width >= 830) view = GUI.Toolbar(new Rect(PanelWidth + 15, 14, 440, 32), view, views, sButton);
        if (!live) Timeline();
    }

    void ModeGroup()
    {
        GUILayout.BeginVertical(sGroup);
        if (live)
        {
            if (linkLost) GUILayout.Label("\u25CB LINK LOST  no answer for " + (Time.realtimeSinceStartup - last).ToString("0") + " s", sWarning);
            else GUILayout.Label("\u25CF LIVE  CODESYS integrated simulation", sText);
            GUILayout.Label($"Desktop simulation, not a Siemens PLC. One exchange is one PLC second; {cycles} so far.", sDim);
        }
        else
        {
            GUILayout.Label("\u25CF REPLAY  Python model day", sText);
            GUILayout.Label("Recorded from sim/plant.py, one row every 10 s. Not a PLC.", sDim);
            GUILayout.BeginHorizontal();
            for (int j = 0; j < Scenarios.Length; j++) if (Pick(j == scenario, Scenarios[j])) LoadScenario(j);
            GUILayout.EndHorizontal();
        }
        GUILayout.EndVertical();
    }

    void FaultGroup(Frame f)
    {
        GUILayout.BeginVertical(sGroup);
        GUILayout.Label("ALARMS AND WARNINGS", sHead);
        int shown = 0;
        if (LampFault(f)) { GUILayout.Label("\u25B2 Fault lamp on (meter, wallbox or limit fault)", sAlarm); shown++; }
        if (f.pred > f.limit) { GUILayout.Label("\u25C6 Forecast above the limit", sWarning); shown++; }
        if (LampShed(f)) { GUILayout.Label("\u25C6 Load shed", sWarning); shown++; }
        if (LampDim(f)) { GUILayout.Label("\u25C6 \u00A714a dim input from the grid operator", sWarning); shown++; }
        if (f.forceComp > 0) { GUILayout.Label("\u25C6 F09 air pressure low, compressor forced on", sWarning); shown++; }
        if (shown == 0) GUILayout.Label("\u25CB No abnormal state", sText);
        GUILayout.EndVertical();
    }

    void QuarterGroup(Frame f)
    {
        GUILayout.BeginVertical(sGroup);
        int q = (int)f.t / 900 * 900;
        GUILayout.Label($"QUARTER HOUR  {Clock(q).Substring(0, 5)} to {Clock(q + 900).Substring(0, 5)}", sHead);
        bool over = f.pred > f.limit;
        GUILayout.Label((over ? "\u25C6 " : "") + $"Forecast {f.pred:0.0} kW", over ? sBigWarn : sBig);
        GUILayout.Label($"Limit    {f.limit,6:0.0} kW   reserve {f.limit - f.pred:0.0} kW", sMono);
        GUILayout.Label($"Average  {(float.IsNaN(f.avg) ? "  (not read)" : f.avg.ToString("0.00").PadLeft(6) + " kW")}   {((int)f.t - q) / 60}:{((int)f.t - q) % 60:00} of 15:00", sMono);
        GUILayout.Label($"Peak today (closed quarters)  {Kw(f.peak)}", sMono);
        GUILayout.Label($"Grid power now {f.grid:0.00} kW   clock {Clock(f.t)}", sDim);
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
        GUILayout.Label("A load drops one second after its flag, as in the plant.", sDim);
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
        float x = PanelWidth + 5, w = Screen.width - x - 10;
        GUILayout.BeginArea(new Rect(x, Screen.height - 52, w, 42), sPanel);
        GUILayout.BeginHorizontal();
        if (GUILayout.Button(paused ? "Play" : "Pause", sButton, GUILayout.Width(70))) paused = !paused;
        if (GUILayout.Button(speed + "x", sButton, GUILayout.Width(60)))
            speed = Speeds[(System.Array.IndexOf(Speeds, speed) + 1) % Speeds.Length];
        GUILayout.Space(8);
        float next = GUILayout.HorizontalSlider(cursor, 0, run.Length - 1, GUILayout.ExpandWidth(true));
        if (Mathf.Abs(next - cursor) > 0.5f) { cursor = next; pose = Settled(Row); }
        GUILayout.Label(Clock(Row.t), sMono, GUILayout.Width(70));
        GUILayout.EndHorizontal();
        GUILayout.EndArea();
    }
}
