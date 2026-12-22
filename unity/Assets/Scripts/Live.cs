using System;
using System.Globalization;
using System.Net.Sockets;
using System.Text;
using UnityEngine;

// Live link to the CODESYS integrated simulation, started by codesys/session.py
// (Start-Live.cmd) with -livePort. Lock-step over a loopback TCP socket, one
// simulated second per exchange: the twin sends its plant values, session.py
// sets the meters, steps the PLC once and answers with a scan-consistent
// snapshot of 25 PLC values and the PLC time in ms.
//
// The twin is the plant here: it runs compressor, heat pump and wallboxes
// from the PLC outputs, as sim/plant.py does. session.py adds the factory
// base load of the day profile in sim/plant.py to the grid power.
public partial class Station
{
    public const int SnapshotFields = 26;   // codesys/session.py "fields" for Lastwaechter, plus PlcMs
    TcpClient client;
    System.Net.Sockets.NetworkStream stream;
    readonly StringBuilder inbox = new StringBuilder();
    readonly byte[] buffer = new byte[4096];
    bool live, verify, waiting, done, linkLost;
    int phase, cycles, port;
    float last, started, energyWh;
    Frame current;
    int plcAlarms;           // F01..F10 of LW_Data.Alarm, bit k-1 is F0k
    float firstAnswer;       // real time of the first answer, for the clock rate
    bool ackPulse;           // DI_BtnAck, the acknowledge button I0.2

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
        guided = !verify;   // the test drives the inputs; the panel then shows the next-step hints as by hand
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
                plcAlarms = Receive(current, plcLamps, r);
                if (cycles == 1) firstAnswer = now;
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
        bool pressOk = f.pressure >= PressureMinBar;
        int ack = ackPulse ? 1 : 0;
        ackPulse = false;
        return new[] { Mathf.RoundToInt(total * 1000), Mathf.RoundToInt(f.comp * 1000), Mathf.RoundToInt(f.hp * 1000),
                       Mathf.RoundToInt(f.wb1 * 1000), Mathf.RoundToInt(f.wb2 * 1000), (int)energy,
                       dim ? 1 : 0, pressOk ? 1 : 0, meterFault ? 1 : 0, limit, ack };
    }

    // PLC seconds per real second since the first answer.
    float ClockRate => cycles > 1 ? (cycles - 1) / Mathf.Max(0.001f, last - firstAnswer) : 0;

    // Snapshot fields: secOfDay GridP_kW Pred_kW DQ_CompBlock DQ_HpSG1 Wb1Set_A Wb2Set_A
    // DQ_LampDim DQ_LampShed DQ_LampFault GridE_Wh F01..F10 Elapsed_s Energy_kWh
    // Record.PAvg_kW Record.Valid PlcMs. Returns the alarm bits, bit k-1 = F0k.
    public static int Receive(Frame f, float[] lamps, float[] r)
    {
        f.t = r[0]; f.grid = r[1]; f.pred = r[2];
        f.shedComp = r[3]; f.shedHp = r[4]; f.wb1A = r[5]; f.wb2A = r[6];
        lamps[0] = r[7]; lamps[1] = r[8]; lamps[2] = r[9];
        int bits = 0;
        for (int k = 0; k < 10; k++) if (r[11 + k] > 0) bits |= 1 << k;
        f.forceComp = r[19];   // F09
        f.shedWb1 = r[5] <= 0 ? 1 : 0; f.shedWb2 = r[6] <= 0 ? 1 : 0;
        f.limWb1 = r[5] > 0 && r[5] < 16 ? 1 : 0; f.limWb2 = r[6] > 0 && r[6] < 16 ? 1 : 0;
        // Average so far as in unity/export.py: energy of the running quarter over its elapsed time.
        f.avg = r[21] > 0 ? r[22] * 3600 / r[21] : f.pred;
        // The PLC keeps closed quarters (LW_Interval.Record) but no day peak:
        // the twin keeps the highest valid one it has seen.
        if (r[24] > 0 && (float.IsNaN(f.peak) || r[23] > f.peak)) f.peak = r[23];
        return bits;
    }

    void ControlsGroup()
    {
        bool f07 = (plcAlarms & F07Bit) != 0;
        GUILayout.BeginVertical(sGroup);
        GUILayout.Label("PLANT INPUTS (twin to PLC)", sHead);
        GUILayout.Label(guided ? "Auto demo: each stage holds for 30 s." : f07 ? "Next: acknowledge F07." : "Next: nothing to do, the PLC runs the loads.",
                        sText, GUILayout.Height(S(28)));
        int mode = Choice("Control", guided ? 0 : 1, "Auto demo", "By hand");
        if ((mode == 0) != guided) { guided = mode == 0; nextChange = Time.time + 1; stage = 0; }
        GUI.enabled = !guided;
        int[] limits = { 140, 150, 160 };
        limit = limits[Choice("Limit", Array.IndexOf(limits, limit), "140 kW", "150 kW", "160 kW")];
        extraLoad = Choice("Extra load", extraLoad ? 1 : 0, "Off", $"+{ExtraKw:0} kW") == 1;
        dim = Choice("\u00A714a dim", dim ? 1 : 0, "Off", "On") == 1;
        leak = Choice("Air leak", leak ? 1 : 0, "Off", "On") == 1;
        meterFault = Choice("Meter fault", meterFault ? 1 : 0, "Off", "On") == 1;
        if (Act("Acknowledge alarms (I0.2)", f07 && !guided)) ackPulse = true;
        GUI.enabled = true;
        GUILayout.Label($"Extra load now {extra:0} kW, meter {energyWh / 1000:0.0} kWh", sDim);
        GUILayout.EndVertical();
    }

    // Closed-loop test (Start-Live.cmd test): dim, meter fault (F01), shedding, low pressure (F09).
    void Check()
    {
        var c = current;
        switch (phase)
        {
            case 0: if (cycles > 2) { dim = true; phase++; } break;
            case 1: if (plcLamps[0] == 1 && c.wb1A == 6 && c.wb2A == 6 && c.wb1 < 5) { dim = false; meterFault = true; phase++; } break;
            case 2: if (plcLamps[2] == 1 && (plcAlarms & 1) != 0) { meterFault = false; extraLoad = true; phase++; } break;
            case 3: if (plcLamps[2] == 0 && plcLamps[1] == 1 && c.grid > 165) { leak = true; phase++; } break;
            case 4: if (c.shedComp == 0 && c.forceComp == 1 && (plcAlarms & F09Bit) != 0 && !float.IsNaN(c.avg) && energyWh > 500) Pass(); break;
        }
    }
}
