using System.Linq;
using NUnit.Framework;
using UnityEngine;

public class StationTests
{
    static readonly string[] Columns =
    {
        "t", "grid", "pred", "avg", "peak", "limit", "pressure", "comp", "hp", "wb1", "wb2", "ev1", "ev2", "wb1A", "wb2A",
        "dim", "shedComp", "shedHp", "shedWb1", "shedWb2", "limWb1", "limWb2", "forceComp",
    };

    [Test]
    public void ColumnsAreTheFrameFields()
    {
        var head = Resources.Load<TextAsset>("run0").text.Split('\n')[0].Trim().Split(',');
        CollectionAssert.AreEqual(Columns, head);
        CollectionAssert.AreEquivalent(Columns, typeof(Station.Frame).GetFields().Select(f => f.Name));
    }

    [Test]
    public void UnknownOrMissingColumnIsRejected()
    {
        string row = string.Join(",", Columns.Select(_ => "0"));
        Assert.Throws<System.FormatException>(() => Station.Load(string.Join(",", Columns.Skip(1)) + "\n" + row.Substring(2)));
        Assert.Throws<System.FormatException>(() => Station.Load(string.Join(",", Columns).Replace("wb1A", "wbA") + "\n" + row));
    }

    [Test]
    public void EveryDayHasOneRowPerTenSeconds()
    {
        for (int s = 0; s < 3; s++)
        {
            var run = Station.LoadRun(s);
            Assert.AreEqual(8640, run.Length);
            Assert.AreEqual(0f, run[0].t);
            Assert.AreEqual(86390f, run[8639].t);
            Assert.AreEqual(new[] { 150f, 140f, 160f }[s], run[100].limit);
        }
    }

    // Reference values printed straight from sim/plant.py run_day (see unity/export.py).
    [Test]
    public void RowsMatchThePythonModel()
    {
        // 140 kW at 08:03:20: every load shed, both cars waiting
        var a = Station.LoadRun(1)[2900];
        Assert.AreEqual(29000f, a.t);
        Assert.AreEqual(117.89f, a.grid, 1e-3f);
        Assert.AreEqual(118.97f, a.pred, 1e-3f);
        Assert.AreEqual(6.7f, a.pressure, 1e-3f);
        Assert.AreEqual((1f, 1f), (a.ev1, a.ev2));
        Assert.AreEqual((1f, 1f, 1f, 1f), (a.shedComp, a.shedHp, a.shedWb1, a.shedWb2));
        Assert.AreEqual((0f, 0f, 0f, 0f), (a.comp, a.hp, a.wb1, a.wb2));

        // 150 kW at 08:05:10: compressor forced on at low pressure, wallboxes shed, heat pump runs
        var b = Station.LoadRun(0)[2911];
        Assert.AreEqual(29110f, b.t);
        Assert.AreEqual(128.52f, b.grid, 1e-3f);
        Assert.AreEqual(1f, b.forceComp);
        Assert.AreEqual(0f, b.shedComp);
        Assert.AreEqual(9f, b.hp);
        Assert.AreEqual((1f, 1f), (b.shedWb1, b.shedWb2));

        // 160 kW at 10:00:10: dim input, both wallboxes limited to 6 A, heat pump at 4.2 kW
        var c = Station.LoadRun(2)[3601];
        Assert.AreEqual(36010f, c.t);
        Assert.AreEqual(1f, c.dim);
        Assert.AreEqual((6f, 6f), (c.wb1A, c.wb2A));
        Assert.AreEqual((4.14f, 4.14f), (c.wb1, c.wb2));
        Assert.AreEqual((1f, 1f), (c.limWb1, c.limWb2));
        Assert.AreEqual((2f, 2f), (c.ev1, c.ev2));
        Assert.AreEqual(4.2f, c.hp, 1e-4f);
        Assert.AreEqual(22f, c.comp);
    }

    [Test]
    public void PanelNamesTheShedLoad()
    {
        var a = Station.LoadRun(1)[2900];
        StringAssert.StartsWith(Station.Warn + "BLOCKED", Station.CompState(a));
        StringAssert.StartsWith(Station.Warn + "OFF, SG1", Station.HpState(a));
        StringAssert.StartsWith(Station.Warn + "SHED", Station.WbState(a, 0));
        var b = Station.LoadRun(0)[2911];
        StringAssert.Contains("FORCED ON", Station.CompState(b));
        Assert.AreEqual("RUN", Station.HpState(b));
        var c = Station.LoadRun(2)[3601];
        Assert.AreEqual(Station.Warn + "LIMITED to 6 A", Station.WbState(c, 1));
        StringAssert.Contains("4.2 kW", Station.HpState(c));
    }

    [Test]
    public void PeakIsTheHighestClosedQuarterSoFar()
    {
        var run = Station.LoadRun(0);
        for (int i = 1; i < run.Length; i++) Assert.GreaterOrEqual(run[i].peak, run[i - 1].peak);
        Assert.Less(run[2880].peak, run[8639].peak);   // 08:00 does not know the day's later peak
    }

    [Test]
    public void FansAndCarsFollowTheRow()
    {
        var f = Station.LoadRun(2)[3601];
        var p = new Station.Pose();
        for (int i = 0; i < 300; i++) p = Station.Advance(p, f, 1 / 30f);
        Assert.AreEqual(1f, p.car1);
        Assert.AreEqual(Station.HpFanRps * 4.2f / 9f, p.hpRps, 0.01f);
        Assert.AreEqual(f.pressure, p.needle, 0.01f);
        var off = f.Copy();
        off.ev1 = 0; off.comp = 0;
        for (int i = 0; i < 300; i++) p = Station.Advance(p, off, 1 / 30f);
        Assert.AreEqual(0f, p.car1);
        Assert.AreEqual(0f, p.compRps);
    }

    // secOfDay GridP Pred CompBlock HpSG1 Wb1Set Wb2Set LampDim LampShed LampFault GridE_Wh
    // F01..F10, Elapsed_s Energy_kWh Record.PAvg_kW Record.Valid PlcMs
    const string Snap = "25238 173.0 172.5 1 0 6 0 1 1 1 2326 1 0 0 0 0 0 1 0 1 0 450 18.75 151.25 1 773350878";

    [Test]
    public void SnapshotMapsToTheFrame()
    {
        Assert.IsFalse(Station.TryParse("25200 173 173 1", Station.SnapshotFields, out _));
        Assert.IsTrue(Station.TryParse(Snap, Station.SnapshotFields, out var r));
        var f = new Station.Frame { peak = float.NaN };
        var lamps = new float[3];
        int bits = Station.Receive(f, lamps, r);
        Assert.AreEqual((25238f, 173f, 172.5f), (f.t, f.grid, f.pred));
        Assert.AreEqual((1f, 0f), (f.shedComp, f.shedHp));
        Assert.AreEqual((0f, 1f), (f.shedWb1, f.shedWb2));
        Assert.AreEqual((1f, 0f), (f.limWb1, f.limWb2));
        CollectionAssert.AreEqual(new[] { 1f, 1f, 1f }, lamps);
        Assert.AreEqual(1 | Station.F07Bit | Station.F09Bit, bits, "F01, F07, F09");
        Assert.AreEqual(1f, f.forceComp);
        Assert.AreEqual(150f, f.avg, 1e-3f, "18.75 kWh in 450 s");
        Assert.AreEqual(151.25f, f.peak);
    }

    [Test]
    public void PeakKeepsTheHighestValidClosedQuarter()
    {
        var f = new Station.Frame { peak = float.NaN };
        var lamps = new float[3];
        float[] Line(float pavg, int valid)
        {
            Station.TryParse(Snap, Station.SnapshotFields, out var r);
            r[23] = pavg; r[24] = valid;
            return r;
        }
        Station.Receive(f, lamps, Line(0, 0));
        Assert.IsNaN(f.peak, "no closed quarter yet");
        Station.Receive(f, lamps, Line(140, 1));
        Station.Receive(f, lamps, Line(190, 0));   // invalid quarter: meter fault during it
        Station.Receive(f, lamps, Line(120, 1));
        Assert.AreEqual(140f, f.peak);
    }

    [Test]
    public void AlarmTextsFollowTheHmiDocument()
    {
        Assert.IsEmpty(Station.AlarmLines(0));
        var all = Station.AlarmLines(0x3FF);
        Assert.AreEqual(10, all.Count);
        CollectionAssert.AreEquivalent(new[] { "F01 Grid meter does not answer", "F02 Grid power implausible", "F03 Grid meter frozen",
            "F04 Sub-meter does not answer", "F05 Wallbox 1 not under control", "F06 Wallbox 2 not under control",
            "F07 15-min limit exceeded", "F08 No reserve", "F09 Compressor forced on", "F10 PLC clock not set" }, all.Select(a => a.text));
        Assert.AreEqual(Station.AlarmClass.Warning, all.Single(a => a.text.StartsWith("F08")).cls);
        Assert.AreEqual(Station.AlarmClass.Info, all.Single(a => a.text.StartsWith("F09")).cls);
        Assert.AreEqual(Station.AlarmClass.Alarm, all.First().cls, "alarms first");
        Assert.AreEqual("F09 Compressor forced on", Station.AlarmLines(Station.F09Bit).Single().text);
        StringAssert.Contains("6.0 bar", Station.F09Reason(5.6f));
        StringAssert.Contains("5.60 bar", Station.F09Reason(5.6f));
    }

    [Test]
    public void MeterFaultMakesTheValuesInvalid()
    {
        Assert.IsTrue(Station.MeterInvalid(1));        // F01
        Assert.IsTrue(Station.MeterInvalid(1 << 2));   // F03
        Assert.IsFalse(Station.MeterInvalid(Station.F07Bit | Station.F09Bit));
        Assert.AreEqual("--", Station.Value(142f, false));
        Assert.AreEqual("--", Station.Value(float.NaN, true));
        Assert.AreEqual("142.0", Station.Value(142f, true));
    }

    [Test]
    public void PanelScalesWithTheWindow()
    {
        Assert.AreEqual(1f, Station.UiScale(1280, 720));
        Assert.AreEqual(2f, Station.UiScale(2600, 1520), 0.01f);
        Assert.LessOrEqual(Station.UiScale(1000, 2000) * Station.PanelWidth, 1000 * 0.42f + 0.01f);
    }

    // A turning part must stay in its own plane: the compressor fan under its
    // grille (world Y), the heat pump fan and the gauge needle in the front (world Z).
    [TestCase("CompFan", 1), TestCase("HpFan", 2), TestCase("Needle", 2)]
    public void TurningPartsStayInTheirPlane(string part, int axis)
    {
        var plant = Object.Instantiate(UnityEditor.AssetDatabase.LoadAssetAtPath<GameObject>("Assets/Plant/Lastwaechter.fbx"));
        try
        {
            var t = plant.GetComponentsInChildren<Transform>(true).First(x => x.name == part);
            var rest = t.localRotation;
            var (lo, hi) = Extent(t, axis);
            foreach (float a in new[] { 30f, 90f, 135f })
            {
                t.localRotation = Station.Turn(rest, a);
                var (l, h) = Extent(t, axis);
                Assert.AreEqual(lo, l, 0.003f, part + " at " + a + " degrees");
                Assert.AreEqual(hi, h, 0.003f, part + " at " + a + " degrees");
            }
        }
        finally { Object.DestroyImmediate(plant); }
    }

    static (float, float) Extent(Transform t, int axis)
    {
        var b = t.GetComponentsInChildren<Renderer>(true).Select(r => r.bounds).Aggregate((x, y) => { x.Encapsulate(y); return x; });
        return (b.min[axis], b.max[axis]);
    }

    // The gauge needle must swing across the dial, not spin about its own length.
    [Test]
    public void NeedleSwingsAcrossTheDial()
    {
        var plant = Object.Instantiate(UnityEditor.AssetDatabase.LoadAssetAtPath<GameObject>("Assets/Plant/Lastwaechter.fbx"));
        try
        {
            var t = plant.GetComponentsInChildren<Transform>(true).First(x => x.name == "Needle");
            var rest = t.localRotation;
            var r = t.GetComponentInChildren<Renderer>();
            float x0 = r.bounds.center.x;
            t.localRotation = Station.Turn(rest, 90);
            Assert.Greater(Mathf.Abs(r.bounds.center.x - x0), 0.02f);
        }
        finally { Object.DestroyImmediate(plant); }
    }
}
