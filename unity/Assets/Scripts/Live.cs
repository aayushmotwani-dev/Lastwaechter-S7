using System;
using System.Globalization;
using System.Net.Sockets;
using System.Text;
using UnityEngine;

// Live link to the CODESYS integrated simulation, started by codesys/session.py
// (Start-Live.cmd) with -livePort. Lock-step over a loopback TCP socket, one
// simulated second per exchange: the twin sends its plant values, session.py
// sets the meters, steps the PLC once and answers with a scan-consistent
// snapshot of 12 PLC values and the PLC time in ms.
//
// The twin is the plant here: it runs compressor, heat pump and wallboxes
// from the PLC outputs, as sim/plant.py does. session.py adds the factory
// base load of the day profile in sim/plant.py to the grid power.
public partial class Station
{
    public const int SnapshotFields = 13;   // codesys/session.py "fields" for Lastwaechter, plus PlcMs
    TcpClient client;
    System.Net.Sockets.NetworkStream stream;
    readonly StringBuilder inbox = new StringBuilder();
    readonly byte[] buffer = new byte[4096];
    bool live, verify, waiting, done, linkLost;
    int phase, cycles, port;
    float last, started, energyWh;
    Frame current;

    // Plant state and the operator's inputs
    bool dim, leak, meterFault, extraLoad, compOn;
    int limit = 150;
    float extra;            // extra base load in kW, ramped by the twin
    double energy = 500;    // grid meter in Wh
    const float ExtraKw = 78f, ExtraRamp = 5f;   // kW, kW per second

    void InitLive()
    {
        var args = Environment.GetCommandLineArgs();
        int i = Array.IndexOf(args, "-livePort");
        if (i < 0 || !int.TryParse(args[i + 1], out port)) return;
        live = true;
        verify = Array.IndexOf(args, "-testLoop") >= 0;
        last = started = Time.realtimeSinceStartup;
        current = new Frame { t = 7 * 3600, pressure = 7.5f, ev1 = 2, ev2 = 2, wb1A = 16, wb2A = 16, limit = limit,
                              avg = float.NaN, peak = float.NaN };
        plcLamps = new float[3];
        pose = Settled(current);
    }

    // One snapshot line: exactly count numbers, or false.
    public static bool TryParse(string line, int count, out float[] values)
    {
        values = null;
        var parts = line.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length != count) return false;
        var v = new float[count];
        for (int i = 0; i < count; i++)
            if (!float.TryParse(parts[i], NumberStyles.Float, CultureInfo.InvariantCulture, out v[i])) return false;
        values = v;
        return true;
    }

    string NextLine()
    {
        while (stream.DataAvailable)
        {
            int n = stream.Read(buffer, 0, buffer.Length);
            if (n <= 0) break;
            inbox.Append(Encoding.UTF8.GetString(buffer, 0, n));
        }
        string text = inbox.ToString();
        int end = text.IndexOf('\n');
        if (end < 0) return null;
        inbox.Remove(0, end + 1);
        return text.Substring(0, end).Trim();
    }

    void Pass()
    {
        done = true;
        Debug.Log("CLOSED LOOP PASS");
        Application.Quit(0);
    }

    void LiveUpdate()
    {
        if (done) return;
        float now = Time.realtimeSinceStartup;
        linkLost = now - last > 6;
        if (now - last > 15) { Debug.LogError("PLC timeout"); Application.Quit(3); return; }
        if (verify && now - started > 90) { Debug.LogError("Timeout phase " + phase); Application.Quit(4); return; }
        try
        {
            if (client == null)
            {
                client = new TcpClient { NoDelay = true };
                client.Connect("127.0.0.1", port);
                stream = client.GetStream();
            }
            string line = waiting ? NextLine() : null;
            if (line != null)
            {
                if (!TryParse(line, SnapshotFields, out var r)) { Debug.LogError("Bad snapshot: " + line); Application.Quit(5); return; }
                last = now;
                waiting = false;
                cycles++;
                Receive(current, plcLamps, r);
                energyWh = r[10];
                Walkthrough();
                if (verify) Check();
            }
            if (!waiting)
            {
                var msg = Encoding.UTF8.GetBytes(string.Join(" ", SendValues()) + "\n");
                stream.Write(msg, 0, msg.Length);
                waiting = true;
            }
        }
        catch (SocketException e) { Debug.LogWarning("PLC link: " + e.Message); client = null; }
        catch (System.IO.IOException e) { Debug.LogWarning("PLC link: " + e.Message); client = null; }
        pose = Advance(pose, current, Time.deltaTime);
        Apply(current, pose);
    }

    // One simulated second of the plant, from the PLC's last outputs (sim/plant.py rules).
    int[] SendValues()
    {
        var f = current;
        if (f.shedComp > 0 || f.pressure > 8.0f) compOn = false;
        else if (f.pressure < 7.0f) compOn = true;
        f.comp = compOn ? CompKw : 0;
        f.hp = f.shedHp > 0 ? 0 : dim ? HpDimKw : HpKw;
        f.wb1 = f.wb1A * KwPerAmp;
        f.wb2 = f.wb2A * KwPerAmp;
        f.pressure = Mathf.Max(5.5f, f.pressure + (compOn ? 0.012f : 0) - 0.004f - (leak ? 0.15f : 0));
        f.ev1 = f.wb1 > 0 ? 2 : 1;
        f.ev2 = f.wb2 > 0 ? 2 : 1;
        f.dim = dim ? 1 : 0;
        f.limit = limit;
        extra = Mathf.MoveTowards(extra, extraLoad ? ExtraKw : 0, ExtraRamp);
        float loads = f.comp + f.hp + f.wb1 + f.wb2;
        float total = 87 + extra + loads;   // session.py reads anything above 87 kW plus the loads as extra base load
        energy += total / 3.6;
        bool pressOk = f.pressure >= 6.0f;
        return new[] { Mathf.RoundToInt(total * 1000), Mathf.RoundToInt(f.comp * 1000), Mathf.RoundToInt(f.hp * 1000),
                       Mathf.RoundToInt(f.wb1 * 1000), Mathf.RoundToInt(f.wb2 * 1000), (int)energy,
                       dim ? 1 : 0, pressOk ? 1 : 0, meterFault ? 1 : 0, limit };
    }

    // Snapshot fields: secOfDay GridP_kW Pred_kW DQ_CompBlock DQ_HpSG1 Wb1Set_A Wb2Set_A
    // DQ_LampDim DQ_LampShed DQ_LampFault GridE_Wh F09_CompForcedOn PlcMs
    public static void Receive(Frame f, float[] lamps, float[] r)
    {
        f.t = r[0]; f.grid = r[1]; f.pred = r[2];
        f.shedComp = r[3]; f.shedHp = r[4]; f.wb1A = r[5]; f.wb2A = r[6];
        lamps[0] = r[7]; lamps[1] = r[8]; lamps[2] = r[9];
        f.forceComp = r[11];
        f.shedWb1 = r[5] <= 0 ? 1 : 0; f.shedWb2 = r[6] <= 0 ? 1 : 0;
        f.limWb1 = r[5] > 0 && r[5] < 16 ? 1 : 0; f.limWb2 = r[6] > 0 && r[6] < 16 ? 1 : 0;
    }

    void ControlsGroup()
    {
        GUILayout.BeginVertical(sGroup);
        GUILayout.Label("PLANT INPUTS (twin to PLC)", sHead);
        if (Pick(guided, guided ? "Auto demo running: take over" : "Run the auto demo"))
        { guided = !guided; nextChange = Time.time + 1; stage = 0; }
        GUI.enabled = !guided;
        GUILayout.BeginHorizontal();
        foreach (int l in new[] { 140, 150, 160 }) if (Pick(limit == l, "Limit " + l + " kW")) limit = l;
        GUILayout.EndHorizontal();
        GUILayout.BeginHorizontal();
        if (Pick(extraLoad, extraLoad ? "Stop extra load" : "Extra load +78 kW")) extraLoad = !extraLoad;
        if (Pick(dim, dim ? "Release \u00A714a dim" : "\u00A714a dim input")) dim = !dim;
        GUILayout.EndHorizontal();
        GUILayout.BeginHorizontal();
        if (Pick(leak, leak ? "Stop air leak" : "Air leak")) leak = !leak;
        if (Pick(meterFault, meterFault ? "Clear meter fault" : "Meter fault")) meterFault = !meterFault;
        GUILayout.EndHorizontal();
        GUI.enabled = true;
        GUILayout.Label($"Extra load now {extra:0} kW, meter {energyWh / 1000:0.0} kWh", sDim);
        GUILayout.EndVertical();
    }

    // Closed-loop test (Start-Live.cmd test): dim, meter fault, shedding, low pressure.
    void Check()
    {
        var c = current;
        switch (phase)
        {
            case 0: if (cycles > 2) { dim = true; phase++; } break;
            case 1: if (plcLamps[0] == 1 && c.wb1A == 6 && c.wb2A == 6 && c.wb1 < 5) { dim = false; meterFault = true; phase++; } break;
            case 2: if (plcLamps[2] == 1) { meterFault = false; extraLoad = true; phase++; } break;
            case 3: if (plcLamps[2] == 0 && plcLamps[1] == 1 && c.grid > 165) { leak = true; phase++; } break;
            case 4: if (c.shedComp == 0 && c.forceComp == 1 && energyWh > 500) Pass(); break;
        }
    }
}
