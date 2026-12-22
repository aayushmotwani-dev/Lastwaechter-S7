using UnityEngine;

// Live auto demo: normal day, §14a dimming, extra load until loads are shed,
// air leak until the compressor is forced on. Each stage holds for 30 s so the
// quarter-hour forecast has time to react. In the closed-loop test it only
// takes the evidence screenshots view10 to view12.
public partial class Station
{
    bool guided = true;
    float nextChange;
    int stage;
    readonly bool[] shot = new bool[3];
    const float StageSeconds = 30f;
    static readonly int[] StageView = { 0, 3, 1, 2 };

    void Evidence(int i)
    {
        if (!verify || shot[i]) return;
        shot[i] = true;
        ScreenCapture.CaptureScreenshot(QaPath("view" + (10 + i) + ".png"));
    }

    void Walkthrough()
    {
        if (plcLamps[0] > 0) Evidence(0);
        if (plcLamps[2] > 0) Evidence(1);
        if (plcLamps[1] > 0 && current.grid > 165) Evidence(2);
        if (verify || !guided || Time.time < nextChange) return;
        dim = stage == 1;
        extraLoad = stage == 2;
        leak = stage == 3;
        meterFault = false;
        view = StageView[stage];
        nextChange = Time.time + StageSeconds;
        stage = (stage + 1) % 4;
    }
}
