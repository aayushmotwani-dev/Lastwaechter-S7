"""End to end: modbus_sim.py as its own process on 127.0.0.1, polled with the
job table of plc/05_LW_Modbus.scl (same function codes, addresses, lengths,
ports and slot order) and decoded as the SCL decodes it. About 5 s."""
import queue
import re
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import modbus_sim as mb
from plant import PHASE_KW_PER_A

HERE = Path(__file__).parent
PLC = HERE.parent / "plc"
SPEED = 0.5           # one plant second every 2 s, so the values hold still between ticks
STATUS = re.compile(r"(\d\d:\d\d:\d\d)\s+grid\s+(-?[\d.]+) kW\s+comp\s+([\d.]+) \(.*?\)\s+"
                    r"hp\s+([\d.]+)\s+wb1\s+([\d.]+) \((\d+) A\)\s+wb2\s+([\d.]+) \((\d+) A\)"
                    r"\s+block=(\d) sg=(\d)(\d) dim=(\d)")


def job_table():
    """job -> (dev, is_write, function code, address, length), read from the SCL."""
    scl = (PLC / "05_LW_Modbus.scl").read_text(encoding="utf-8")
    rows = re.findall(r"(?:(\d+):|ELSE)\s*#dev := (\d); #isWrite := (TRUE|FALSE); "
                      r"#mode := (\d+); #addr := (\d+); #dataLen := (\d+);", scl)
    table = {int(j or 7): (int(d), w == "TRUE", int(m) - 100, int(a), int(n))
             for j, d, w, m, a, n in rows}      # MB_MODE 101-116 = function code 1-16
    assert sorted(table) == list(range(1, 8)), table
    return table


def remote_ports():
    db = (PLC / "02_LW_GlobalDBs.db").read_text(encoding="utf-8")
    return {int(i): int(p) for i, p in re.findall(r"Conn\[(\d)\]\.RemotePort := (\d+);", db)}


def job_of_slot(slot):
    return 1 if slot % 2 == 1 else slot // 2 + 1      # as "Select the job" in the SCL


def dint(hi, lo):
    v = (hi << 16) | lo
    return v - (1 << 32) if v & 0x80000000 else v


def free_base():
    for base in range(31020, 40000, 10):
        try:
            for i in range(4):
                with socket.socket() as s:
                    s.bind(("127.0.0.1", base + i))
            return base
        except OSError:
            continue
    raise RuntimeError("no four free ports")


class JobTable(unittest.TestCase):
    def test_job_table_matches_the_io_list(self):
        doc = (HERE.parent / "docs" / "02-io-list.md").read_text(encoding="utf-8")
        rows = re.findall(r"(?m)^\| (\d) \|[^|]+\|[^|]+\| (\d) \| (\d+) \| (\d+)[^|]*\| (\d+) \| (\d+) \|",
                          doc)
        self.assertEqual({int(j): (int(d), int(m) - 100 == 6, int(m) - 100, int(a), int(n))
                          for j, d, m, fc, a, n in rows if int(fc) == int(m) - 100},
                         job_table())


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.base = free_base()
        self.proc = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "modbus_sim.py"), "--host", "127.0.0.1",
             "--port", str(self.base), "--speed", str(SPEED), "--start", "09:00",
             "--print", "86400"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.lines = queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(l) for l in self.proc.stdout],
                         daemon=True).start()
        for _ in range(4):
            self.assertIn("on 127.0.0.1:", self.lines.get(timeout=5))
        self.socks, self.tid = {}, 0

    def tearDown(self):
        for s in self.socks.values():
            s.close()
        try:
            self.proc.communicate("quit\n", timeout=3)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.communicate()

    def status(self):
        self.proc.stdin.write("status\n")
        self.proc.stdin.flush()
        while True:
            m = STATUS.search(self.lines.get(timeout=3))
            if m:
                return m.groups()

    def wait_for_clock(self, hhmmss):
        end = time.monotonic() + 3 / SPEED
        while time.monotonic() < end:
            st = self.status()
            if st[0] == hhmmss:
                return st
            time.sleep(0.05)
        self.fail(f"plant clock never reached {hhmmss}")

    def request(self, dev, pdu):
        """One MB_CLIENT request on the connection of device dev (1..4)."""
        s = self.socks.get(dev)
        if s is None:
            port = self.base + remote_ports()[dev] - remote_ports()[1]
            s = self.socks[dev] = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.tid += 1
        s.sendall(struct.pack(">HHHB", self.tid, 0, len(pdu) + 1, 255) + pdu)
        tid, pid, length, unit = struct.unpack(">HHHB", mb._recv_exact(s, 7))
        self.assertEqual((tid, pid, unit), (self.tid, 0, 255))
        return mb._recv_exact(s, length - 1)

    def round(self, set_a, out_word):
        """Slots 1-12 in PLC order. Returns the values the SCL decodes."""
        jobs, out = job_table(), {}
        writes = {4: set_a[0], 6: set_a[1], 7: out_word}
        for slot in range(1, 13):
            job = job_of_slot(slot)
            dev, is_write, fc, addr, n = jobs[job]
            if is_write:
                pdu = struct.pack(">BHH", fc, addr, writes[job] & 0xFFFF)
                self.assertEqual(self.request(dev, pdu), pdu, f"job {job}")
                continue
            resp = self.request(dev, struct.pack(">BHH", fc, addr, n))
            self.assertEqual(resp[:2], bytes([fc, 2 * n]), f"job {job}")
            r = struct.unpack(f">{n}H", resp[2:])
            if job == 1:
                out["GridP_kW"] = dint(r[0], r[1]) / 1000.0
                out["GridE_Wh"] = (r[2] << 16) | r[3]
            elif job == 2:
                out["HpP_kW"], out["CompP_kW"] = dint(r[0], r[1]) / 1000.0, dint(r[2], r[3]) / 1000.0
            elif job in (3, 5):
                k = "Wb1" if job == 3 else "Wb2"
                out[k + "P_kW"], out[k + "InUse_A"] = dint(r[0], r[1]) / 1000.0, r[3]
        return out

    def check(self, v, st):
        _, grid, comp, hp, wb1, a1, wb2, a2 = st[:8]
        for key, shown in (("GridP_kW", grid), ("CompP_kW", comp), ("HpP_kW", hp),
                           ("Wb1P_kW", wb1), ("Wb2P_kW", wb2)):
            self.assertAlmostEqual(v[key], float(shown), delta=0.051, msg=key)
        self.assertEqual((v["Wb1InUse_A"], v["Wb2InUse_A"]), (int(a1), int(a2)))

    def test_plc_job_sequence(self):
        self.assertEqual(job_table()[1][1:], (False, 4, 0, 5))     # meter: FC 4, IR 0, 5 regs
        self.assertEqual({d: p - 5020 for d, p in remote_ports().items()},
                         {1: 0, 2: 1, 3: 2, 4: 3})                 # meter, sub, wb1, wb2
        self.assertEqual(list(mb.make_devices()), ["meter", "sub", "wb1", "wb2"])

        st = self.wait_for_clock("09:00:01")
        v1 = self.round((6, 0), 0b1011)      # wb1 6 A, wb2 paused, block, SG 1:0, dim
        self.check(v1, st)
        self.assertEqual((v1["Wb1InUse_A"], v1["Wb2InUse_A"]), (16, 16))

        # the tick after the writes takes them over (relays at once)...
        st = self.wait_for_clock("09:00:02")
        v2 = self.round((6, 0), 0b1011)
        self.check(v2, st)
        self.assertEqual(st[8:], ("1", "1", "0", "1"))             # block=1 sg=10 dim=1
        # ...and the wallboxes report the new current one tick later
        st = self.wait_for_clock("09:00:03")
        v3 = self.round((6, 0), 0b1011)
        self.check(v3, st)
        self.assertEqual((v3["Wb1InUse_A"], v3["Wb2InUse_A"]), (6, 0))
        self.assertAlmostEqual(v3["Wb1P_kW"], 6 * PHASE_KW_PER_A, delta=0.001)
        self.assertEqual((v3["Wb2P_kW"], v3["HpP_kW"], v3["CompP_kW"]), (0.0, 0.0, 0.0))
        # energy counter in Wh against the power in kW of the same second
        self.assertAlmostEqual(v3["GridE_Wh"] - v2["GridE_Wh"],
                               v3["GridP_kW"] * 1000 / 3600, delta=1.0)

if __name__ == "__main__":
    unittest.main()
