using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using UnityEngine;

// Lastwaechter twin. The plant corner is the Blender model of unity/plant_fbx.py
// (Assets/Plant/Lastwaechter.fbx). It is driven by one 10 s row of the Python
// model day (replay) or by one CODESYS snapshot per simulated second (Live.cs).
// Loads, lamps, cars and displays show the signals as they are. Only the fan
// spin, the gauge needle and the cars driving in and out are animated.
public partial class Station : MonoBehaviour
{
    // One row. The names are the column names of Resources/run*.csv
    // (unity/export.py), so Load() fails on a missing or unknown column.
    [Serializable]
    public class Frame
    {
        public float t, grid, pred, avg, peak, limit, pressure, comp, hp, wb1, wb2;
        public float ev1, ev2, wb1A, wb2A, dim, shedComp, shedHp, shedWb1, shedWb2, limWb1, limWb2, forceComp;

        public Frame Copy() => (Frame)MemberwiseClone();
        public float Ev(int i) => i == 0 ? ev1 : ev2;
        public float Wb(int i) => i == 0 ? wb1 : wb2;
        public float WbA(int i) => i == 0 ? wb1A : wb2A;
        public float ShedWb(int i) => i == 0 ? shedWb1 : shedWb2;
        public float LimWb(int i) => i == 0 ? limWb1 : limWb2;
        public bool AnyShed => shedComp > 0 || shedHp > 0 || shedWb1 > 0 || shedWb2 > 0;
    }

    // Display state between rows: cars parked 0..1, fan angle and speed, needle.
    public struct Pose
    {
        public float car1, car2, compAngle, hpAngle, compRps, hpRps, needle;
    }

    [Serializable] public class Lamp { public string name; public float[] on, off; public float emit; }
    [Serializable] public class Finish { public string name; public float[] color; public float metal, rough, coat, glass; }
    [Serializable] public class Look { public Finish[] materials; public Lamp[] lamps; }

    // Model values (sim/plant.py)
    public const float CompKw = 22f, HpKw = 9f, HpDimKw = 4.2f, KwPerAmp = 0.69f, RowSeconds = 10f;
    // Display only
    public const float CarTime = 3f;                       // driving in or out, s
    public const float CompFanRps = 4f, HpFanRps = 2.5f;   // spin at full power, slower than real so the blades stay visible

    public Look look;
    public Transform model;

    Transform compFan, hpFan, needle;
    Transform[] cars, cables;
    Quaternion compRest, hpRest, needleRest;
    Vector3[] carRest;
    Renderer[] wbLed, wbCable;
    readonly Dictionary<string, Renderer[]> lampRenderers = new Dictionary<string, Renderer[]>();
    MaterialPropertyBlock block;
    TextMesh meterText, plcText, compText, hpText;
    TextMesh[] wbText;
    Camera lens;

    Frame[] run;
    int scenario, view;
    float cursor, speed = 60;
    bool paused, qa;
    Pose pose = new Pose { needle = 7.5f };
    public static readonly string[] Scenarios = { "Limit 150 kW", "140 kW", "160 kW" };
    readonly string[] views = { "Overview", "Meter", "Compressor", "Wallboxes" };

    // ---------------------------------------------------------------- data

    public static Frame[] Load(string csv)
    {
        var lines = csv.Split('\n').Select(l => l.Trim()).Where(l => l.Length > 0).ToArray();
        var head = lines[0].Split(',');
        var all = typeof(Frame).GetFields();
        var fields = head.Select(h => all.FirstOrDefault(f => f.Name == h)
                                      ?? throw new FormatException("Unknown column " + h)).ToArray();
        var missing = all.Select(f => f.Name).Except(head).ToArray();
        if (missing.Length > 0) throw new FormatException("Missing columns " + string.Join(", ", missing));
        var frames = new Frame[lines.Length - 1];
        for (int i = 1; i < lines.Length; i++)
        {
            var cells = lines[i].Split(',');
            if (cells.Length != head.Length) throw new FormatException("Row " + i + " has " + cells.Length + " cells");
            var f = new Frame();
            for (int c = 0; c < cells.Length; c++)
                fields[c].SetValue(f, float.Parse(cells[c], CultureInfo.InvariantCulture));
            frames[i - 1] = f;
        }
        return frames;
    }

    public static Frame[] LoadRun(int s) => Load(Resources.Load<TextAsset>("run" + s).text);

    // Moves the display state on by dt seconds of wall-clock time.
    public static Pose Advance(Pose p, Frame f, float dt)
    {
        p.car1 = Mathf.MoveTowards(p.car1, f.ev1 > 0 ? 1 : 0, dt / CarTime);
        p.car2 = Mathf.MoveTowards(p.car2, f.ev2 > 0 ? 1 : 0, dt / CarTime);
        float k = 1 - Mathf.Exp(-dt / 0.8f);   // fans spin up and down in about two seconds
        p.compRps = Mathf.Lerp(p.compRps, f.comp > 0 ? CompFanRps : 0, k);
        p.hpRps = Mathf.Lerp(p.hpRps, HpFanRps * Mathf.Clamp01(f.hp / HpKw), k);
        if (p.compRps < 0.01f) p.compRps = 0;
        if (p.hpRps < 0.01f) p.hpRps = 0;
        p.compAngle = (p.compAngle + p.compRps * 360 * dt) % 360;
        p.hpAngle = (p.hpAngle + p.hpRps * 360 * dt) % 360;
        p.needle = Mathf.Lerp(p.needle, f.pressure, 1 - Mathf.Exp(-dt / 0.3f));
        return p;
    }

    // The settled display state of a row, for checks and jumps.
    public static Pose Settled(Frame f) => new Pose
    {
        car1 = f.ev1 > 0 ? 1 : 0, car2 = f.ev2 > 0 ? 1 : 0, needle = f.pressure,
        compRps = f.comp > 0 ? CompFanRps : 0, hpRps = HpFanRps * Mathf.Clamp01(f.hp / HpKw),
    };

    // ---------------------------------------------------------------- state words
    // Panel and device displays use the same words. Abnormal states start with
    // the warning symbol, so they never rely on colour alone.

    public const string Warn = "\u25C6 ";

    public static string CompState(Frame f) =>
        f.forceComp > 0 ? Warn + "FORCED ON, air pressure low (F09)"
        : f.shedComp > 0 ? Warn + "BLOCKED by load control"
        : f.comp > 0 ? "RUN" : "STANDBY";

    public static string HpState(Frame f) =>
        f.shedHp > 0 ? Warn + "OFF, SG1 block by load control"
        : f.dim > 0 && f.hp > 0 ? Warn + "LIMITED to 4.2 kW (\u00A714a)"
        : f.hp > 0 ? "RUN" : "OFF";

    public static string WbState(Frame f, int i) =>
        f.Ev(i) <= 0 ? "No car"
        : f.ShedWb(i) > 0 ? Warn + "SHED, 0 A"
        : f.LimWb(i) > 0 ? Warn + $"LIMITED to {f.WbA(i):0} A"
        : f.Wb(i) > 0 ? $"CHARGING {f.WbA(i):0} A" : "Car connected, not charging";

    public static bool Abnormal(string state) => state.StartsWith(Warn);

    public static string Clock(float t)
    {
        int s = Mathf.RoundToInt(t) % 86400;
        return $"{s / 3600:00}:{s / 60 % 60:00}:{s % 60:00}";
    }

    // ---------------------------------------------------------------- scene

    static Transform Find(Transform root, string name) =>
        root.GetComponentsInChildren<Transform>(true).FirstOrDefault(t => t.name == name)
        ?? throw new MissingReferenceException("Plant model has no " + name);

    static Renderer[] WithMaterial(Transform root, string material) =>
        root.GetComponentsInChildren<Renderer>(true).Where(r => r.sharedMaterial && r.sharedMaterial.name == material).ToArray();

    public void Bind()
    {
        if (compFan) return;
        block = new MaterialPropertyBlock();
        compFan = Find(model, "CompFan"); hpFan = Find(model, "HpFan"); needle = Find(model, "Needle");
        compRest = compFan.localRotation; hpRest = hpFan.localRotation; needleRest = needle.localRotation;
        cars = new[] { Find(model, "Car1"), Find(model, "Car2") };
        carRest = cars.Select(c => c.localPosition).ToArray();
        cables = new[] { Find(model, "Wb1Cable"), Find(model, "Wb2Cable") };
        wbLed = new[] { Find(model, "Wb1Led").GetComponent<Renderer>(), Find(model, "Wb2Led").GetComponent<Renderer>() };
        wbCable = cables.Select(c => c.GetComponent<Renderer>()).ToArray();
        foreach (var n in new[] { "lamp_dim", "lamp_shed", "lamp_fault" }) lampRenderers[n] = WithMaterial(model, n);

        var lcd = new Color(0.86f, 0.93f, 0.88f);
        meterText = Display("MeterText", 0.075f, lcd);
        plcText = Display("PlcText", 0.075f, lcd);
        compText = Display("CompText", 0.07f, lcd);
        hpText = Display("HpText", 0.07f, lcd);
        wbText = new[] { Display("Wb1Text", 0.04f, lcd), Display("Wb2Text", 0.04f, lcd) };
    }

    // Text in a display window. Every window faces the viewer side (+Z).
    TextMesh Display(string anchor, float size, Color ink)
    {
        var a = Find(model, anchor);
        var go = new GameObject(anchor + " text");
        go.transform.SetParent(a, false);
        go.transform.rotation = Quaternion.LookRotation(Vector3.back, Vector3.up);
        var t = go.AddComponent<TextMesh>();
        t.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        go.GetComponent<MeshRenderer>().sharedMaterial = t.font.material;
        t.fontSize = 96;
        t.characterSize = size * 10f / 96f;
        t.anchor = TextAnchor.MiddleLeft;
        t.alignment = TextAlignment.Left;
        t.color = ink;
        return t;
    }

    void Emit(Renderer r, Color baseColor, Color emission)
    {
        r.GetPropertyBlock(block);
        block.SetColor("_Color", baseColor);
        block.SetColor("_EmissionColor", emission);
        r.SetPropertyBlock(block);
    }

    static Color Lin(float[] c) => new Color(c[0], c[1], c[2]).gamma;

    void SetLamp(string name, IEnumerable<Renderer> rs, bool on, float strength = 1)
    {
        var l = look.lamps.First(x => x.name == name);
        foreach (var r in rs) Emit(r, Lin(on ? l.on : l.off), on ? Lin(l.on) * l.emit * strength : Color.black);
    }

    float[] plcLamps;   // live: DQ_LampDim, DQ_LampShed, DQ_LampFault as read from the PLC

    public bool LampDim(Frame f) => plcLamps != null ? plcLamps[0] > 0 : f.dim > 0;
    public bool LampShed(Frame f) => plcLamps != null ? plcLamps[1] > 0 : f.AnyShed;
    public bool LampFault(Frame f) => plcLamps != null && plcLamps[2] > 0;   // the model day has no meter faults

    // plant_fbx.py builds fans and the needle to turn about their Blender Z axis.
    // The FBX export (Y up) makes that the local Y axis here, not Z.
    public static Quaternion Turn(Quaternion rest, float degrees) => rest * Quaternion.AngleAxis(degrees, Vector3.up);

    public void Apply(Frame f, Pose p)
    {
        compFan.localRotation = Turn(compRest, p.compAngle);
        hpFan.localRotation = Turn(hpRest, p.hpAngle);
        // 0 to 10 bar over 270 degrees, 5 bar straight up, clockwise as seen from the front.
        needle.localRotation = Turn(needleRest, (Mathf.Clamp(p.needle, 0, 10) - 5) * 27);

        float breathe = 0.65f + 0.35f * Mathf.Sin(Time.unscaledTime * 2.4f);
        for (int i = 0; i < 2; i++)
        {
            float k = i == 0 ? p.car1 : p.car2;
            float e = k * k * (3 - 2 * k);
            cars[i].gameObject.SetActive(k > 0);
            cars[i].localPosition = carRest[i] + new Vector3(0, 0, 7f * (1 - e));
            cables[i].gameObject.SetActive(k >= 1);
            bool charging = f.Wb(i) > 0, connected = f.Ev(i) > 0;
            SetLamp("wb" + (i + 1) + "_led", new[] { wbLed[i] }, connected, charging ? breathe : 0.35f);
            SetLamp("wb" + (i + 1) + "_cable", new[] { wbCable[i] }, charging, breathe);
            wbText[i].text = WbDisplay(f, i);
        }
        SetLamp("lamp_dim", lampRenderers["lamp_dim"], LampDim(f));
        SetLamp("lamp_shed", lampRenderers["lamp_shed"], LampShed(f));
        SetLamp("lamp_fault", lampRenderers["lamp_fault"], LampFault(f));

        meterText.text = $"{f.grid:0.00} kW";
        // The PLC's own display: no forecast while the grid meter value is not valid.
        plcText.text = $"{Clock(f.t)}\nFC  {(live && MeterInvalid(plcAlarms) ? "--" : f.pred.ToString("0.0", CultureInfo.InvariantCulture))} kW\nLIM {f.limit:0} kW";
        compText.text = f.forceComp > 0 ? "FORCED ON" : f.shedComp > 0 ? "BLOCKED" : (f.comp > 0 ? "RUN " : "STBY ") + p.needle.ToString("0.0", CultureInfo.InvariantCulture) + " bar";
        hpText.text = f.shedHp > 0 ? "SG1 OFF" : f.hp.ToString("0.0", CultureInfo.InvariantCulture) + " kW";
    }

    static string WbDisplay(Frame f, int i) =>
        f.Ev(i) <= 0 ? "READY" : f.ShedWb(i) > 0 ? "PAUSED"
        : f.Wb(i) > 0 ? f.Wb(i).ToString("0.0", CultureInfo.InvariantCulture) + " kW\n" + f.WbA(i).ToString("0") + " A" : "CONNECTED";

    // What the scene shows against what the row says; empty when they agree.
    public List<string> Mismatches(Frame f, Pose p)
    {
        var bad = new List<string>();
        void Check(bool ok, string what) { if (!ok) bad.Add(what); }
        for (int i = 0; i < 2; i++)
        {
            Check(cars[i].gameObject.activeSelf == f.Ev(i) > 0, "car " + (i + 1));
            Check(cables[i].gameObject.activeSelf == f.Ev(i) > 0, "cable " + (i + 1));
            Check(Glows(wbCable[i]) == f.Wb(i) > 0, "charging light " + (i + 1));
        }
        Check(p.compRps > 0 == f.comp > 0, "compressor fan");
        Check(p.hpRps > 0 == f.hp > 0, "heat pump fan");
        Check(Mathf.Abs(p.needle - f.pressure) < 0.05f, "pressure gauge");
        Check(Glows(lampRenderers["lamp_dim"][0]) == f.dim > 0, "dim lamp");
        Check(Glows(lampRenderers["lamp_shed"][0]) == f.AnyShed, "shed lamp");
        Check(compText.text.StartsWith("BLOCKED") == (f.shedComp > 0 && f.forceComp <= 0), "compressor display");
        Check(hpText.text.StartsWith("SG1") == f.shedHp > 0, "heat pump display");
        Check(meterText.text == f.grid.ToString("0.00", CultureInfo.InvariantCulture) + " kW", "meter");
        return bad;
    }

    bool Glows(Renderer r)
    {
        r.GetPropertyBlock(block);
        return block.GetColor("_EmissionColor").maxColorComponent > 0.01f;
    }

    // ---------------------------------------------------------------- replay

    Frame Row => run[Mathf.Clamp((int)cursor, 0, run.Length - 1)];

    void LoadScenario(int s)
    {
        scenario = s;
        run = LoadRun(s);
        cursor = Mathf.Min(cursor, run.Length - 1);
    }

    // Camera views: (eye, target, horizontal field of view of the 3D area).
    static readonly (Vector3 eye, Vector3 at, float hfov)[] Views =
    {
        (new Vector3(-1.2f, 2.8f, 7.8f), new Vector3(-1.0f, 1.0f, -1.5f), 74f),
        (new Vector3(3.0f, 1.75f, 0.2f), new Vector3(4.6f, 1.35f, -2.75f), 52f),
        (new Vector3(0.3f, 1.75f, 1.6f), new Vector3(1.6f, 0.85f, -2.3f), 62f),
        (new Vector3(-1.0f, 3.0f, 6.2f), new Vector3(-4.3f, 0.9f, -2.2f), 52f),
    };

    void Start()
    {
        Bind();
        lens = Camera.main;
        Application.targetFrameRate = 60;
        Application.runInBackground = true;
        DynamicGI.UpdateEnvironment();
        QualitySettings.shadowDistance = 25;
        QualitySettings.shadowResolution = ShadowResolution.VeryHigh;
        QualitySettings.antiAliasing = 4;
        var args = Environment.GetCommandLineArgs();
        qa = args.Contains("-verifyTwin");
        record = Array.IndexOf(args, "-recordPreview") is int r && r >= 0 && r + 1 < args.Length ? args[r + 1] : null;
        LoadScenario(0);
        cursor = 7 * 360 + 150;   // 07:25, five minutes before the first car
        pose = Settled(Row);
        InitLive();
        Aim(true);
        StartCoroutine(FitWindow());
        if (qa) StartCoroutine(Verify());
        if (record != null) StartCoroutine(Record());
    }

    void Aim(bool snap)
    {
        float w = Screen.width;
        float panel = PanelPixels;
        lens.rect = w > 2 * panel ? new Rect(panel / w, 0, 1 - panel / w, 1) : new Rect(0, 0, 1, 1);
        var v = Views[view];
        float dt = record != null ? 1 / 30f : Time.unscaledDeltaTime;
        float k = snap ? 1 : 1 - Mathf.Exp(-1.6f * dt);   // a gentle glide of about two seconds
        lens.transform.position = Vector3.Lerp(lens.transform.position, v.eye, k);
        lens.transform.rotation = Quaternion.Slerp(lens.transform.rotation, Quaternion.LookRotation(v.at - v.eye), k);
        float vfov = 2 * Mathf.Atan(Mathf.Tan(v.hfov * Mathf.Deg2Rad / 2) / lens.aspect) * Mathf.Rad2Deg;
        lens.fieldOfView = Mathf.Lerp(lens.fieldOfView, vfov, k);
    }

    void Update()
    {
        Aim(false);
        if (live) { LiveUpdate(); return; }
        if (record != null || qa) return;
        if (!paused)
        {
            cursor += Time.deltaTime * speed / RowSeconds;
            if (cursor >= run.Length - 1) cursor = 0;
        }
        pose = Advance(pose, Row, Time.deltaTime);
        Apply(Row, pose);
    }

    // Reference rows: scenario, row, view. -verifyTwin fails on any mismatch.
    public static readonly (int scenario, int row, int view)[] Checks = { (1, 2900, 0), (0, 2911, 2), (2, 3601, 3) };

    System.Collections.IEnumerator Verify()
    {
        int n = 0;
        foreach (var (s, row, v) in Checks)
        {
            LoadScenario(s);
            cursor = row;
            view = v;
            Aim(true);
            pose = Settled(Row);
            Apply(Row, pose);
            yield return new WaitForSeconds(0.8f);
            var bad = Mismatches(Row, pose);
            if (bad.Count > 0) { Debug.LogError($"TWIN FAIL {Scenarios[s]} {Clock(Row.t)}: {string.Join(", ", bad)}"); Application.Quit(2); yield break; }
            yield return new WaitForEndOfFrame();
            ScreenCapture.CaptureScreenshot(QaPath("view" + n++ + ".png"));
            Debug.Log($"Verified {Scenarios[s]} {Clock(Row.t)}: compressor {CompState(Row)}, heat pump {HpState(Row)}, wallboxes {WbState(Row, 0)} / {WbState(Row, 1)}");
        }
        yield return null;
        Debug.Log("TWIN PASS");
        Application.Quit(0);
    }

    static string QaPath(string file) =>
        System.IO.Path.GetFullPath(System.IO.Path.Combine(Application.dataPath, "..", "..", "unity", "QA", file));

    string record;

    // -recordPreview <folder>: a scripted tour as 30 fps PNG frames.
    // (scenario, from, to as clock seconds, replay speed, view)
    static readonly (int s, float from, float to, float speed, int view)[] Tour =
    {
        (0, 26880, 27120, 60, 0),    // 07:28 the first car arrives
        (0, 27120, 27420, 60, 3),    // wallbox 1 is shed on arrival, then charges
        (0, 28740, 29100, 60, 2),    // 07:59 second car, compressor forced on at low pressure
        (1, 28800, 29400, 120, 1),   // 140 kW: forecast at the limit, loads shed
        (2, 35940, 36300, 60, 3),    // 160 kW, 10:00 the dim input limits both wallboxes to 6 A
    };

    System.Collections.IEnumerator Record()
    {
        System.IO.Directory.CreateDirectory(record);
        int frame = 0;
        bool first = true;
        foreach (var (s, from, to, sp, v) in Tour)
        {
            LoadScenario(s);
            view = v;
            cursor = from / RowSeconds;
            if (first) { pose = Settled(Row); Aim(true); first = false; }
            for (float t = from; t < to; t += sp / 30f)
            {
                cursor = t / RowSeconds;
                pose = Advance(pose, Row, 1 / 30f);
                Apply(Row, pose);
                yield return new WaitForEndOfFrame();
                ScreenCapture.CaptureScreenshot(System.IO.Path.Combine(record, $"f{frame++:0000}.png"));
            }
        }
        Application.Quit(0);
    }
}
