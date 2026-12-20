"""Modbus TCP simulator for Lastwaechter S7. Python standard library only.

Four devices, one TCP port each: grid meter, sub-meter, wallbox 1, wallbox 2.
Function codes 3, 4, 6 and 16. The register map is an example map defined
for this project (docs/02-io-list.md), not the map of a real product.

    python modbus_sim.py                     # 127.0.0.1, ports 5020-5023, real time
    python modbus_sim.py --host 0.0.0.0 --speed 10 --start 07:30

Commands while running: "meter off", "meter on", "meter freeze", "meter run",
"meter bad", "meter good", "sub off", "wb1 off", "wb2 off" (and "on"),
"wb1 stuck", "wb1 free" (same for wb2), "status", "quit".
"""
import argparse
import socket
import socketserver
import struct
import threading
import time

from plant import Plant

EX_FUNCTION, EX_ADDRESS, EX_VALUE = 1, 2, 3
BASE_PORT = 5020
IDLE_TIMEOUT_S = 60.0     # drop a connection that sends nothing for this long
# ponytail: one lock for all devices and the plant; per-device locks if it ever matters
LOCK = threading.Lock()


class Device:
    def __init__(self, name, n_ir, n_hr, hr_ok=None):
        self.name = name
        self.ir = [0] * n_ir
        self.hr = [0] * n_hr
        self.hr_ok = hr_ok or (lambda addr, value: True)
        self.written = False      # set on every accepted write, cleared by sync()
        self.online = True        # False: requests get no answer (cable pulled)
        self.frozen = False       # True: input registers stop updating
        self.bad = False          # True: meter reports an impossible power
        self.stuck = False        # True: wallbox accepts setpoints but ignores them


def wallbox_ok(addr, value):
    return addr != 0 or value == 0 or 6 <= value <= 16


def _exception(fc, code):
    return bytes([fc | 0x80, code])


def _write(dev, fc, addr, values):
    if addr + len(values) > len(dev.hr):
        return _exception(fc, EX_ADDRESS)
    if not all(dev.hr_ok(addr + i, v) for i, v in enumerate(values)):
        return _exception(fc, EX_VALUE)
    with LOCK:
        dev.hr[addr:addr + len(values)] = values
        dev.written = True
    return None


def handle_pdu(dev, pdu):
    """Answer one request PDU (function code + data). Returns the response PDU."""
    fc = pdu[0]
    # a request of the wrong length is malformed (exception 3), whatever it contains
    if fc in (3, 4, 6) and len(pdu) != 5:
        return _exception(fc, EX_VALUE)
    try:
        if fc in (3, 4):
            addr, qty = struct.unpack(">HH", pdu[1:5])
            regs = dev.hr if fc == 3 else dev.ir
            if not 1 <= qty <= 125:
                return _exception(fc, EX_VALUE)
            if addr + qty > len(regs):
                return _exception(fc, EX_ADDRESS)
            with LOCK:
                data = regs[addr:addr + qty]
            return struct.pack(f">BB{qty}H", fc, 2 * qty, *data)
        if fc == 6:
            addr, value = struct.unpack(">HH", pdu[1:5])
            return _write(dev, fc, addr, [value]) or bytes(pdu[:5])
        if fc == 16:
            addr, qty, count = struct.unpack(">HHB", pdu[1:6])
            if not 1 <= qty <= 123 or len(pdu) != 6 + count:
                return _exception(fc, EX_VALUE)
            values = list(struct.unpack(f">{qty}H", pdu[6:6 + count]))
            return _write(dev, fc, addr, values) or struct.pack(">BHH", fc, addr, qty)
    except struct.error:
        return _exception(fc, EX_VALUE)
    return _exception(fc, EX_FUNCTION)


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        dev = self.server.device
        self.request.settimeout(IDLE_TIMEOUT_S)
        try:
            while True:
                head = _recv_exact(self.request, 7)
                if head is None:
                    return
                tid, pid, length, unit = struct.unpack(">HHHB", head)
                if pid != 0 or not 2 <= length <= 254:
                    return                      # not Modbus TCP: drop the connection
                pdu = _recv_exact(self.request, length - 1)
                if pdu is None:
                    return
                if not dev.online:
                    continue
                resp = handle_pdu(dev, pdu)
                self.request.sendall(struct.pack(">HHHB", tid, 0, len(resp) + 1, unit) + resp)
        except OSError:
            return


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, addr, device):
        super().__init__(addr, Handler)
        self.device = device


def request(host, port, pdu, unit=1, tid=1, timeout=2.0):
    """Minimal client: send one PDU, return the response PDU. Used by the tests."""
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.sendall(struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu)
        head = _recv_exact(s, 7)
        rtid, pid, length, runit = struct.unpack(">HHHB", head)
        if (rtid, pid, runit) != (tid, 0, unit):
            raise ValueError("MBAP header does not match the request")
        return _recv_exact(s, length - 1)


def i32_words(value):
    """Signed 32-bit value to two registers, high word first."""
    v = int(round(value)) & 0xFFFFFFFF
    return [v >> 16, v & 0xFFFF]


def words_i32(hi, lo):
    v = (hi << 16) | lo
    return v - (1 << 32) if v & 0x80000000 else v


def make_devices():
    return {
        "meter": Device("meter", n_ir=5, n_hr=0),
        "sub": Device("sub", n_ir=4, n_hr=1),
        "wb1": Device("wb1", n_ir=4, n_hr=1, hr_ok=wallbox_ok),
        "wb2": Device("wb2", n_ir=4, n_hr=1, hr_ok=wallbox_ok),
    }


def sync(plant, devs):
    """Copy PLC writes into the plant and plant values into the registers. Hold LOCK."""
    sub = devs["sub"]
    word = sub.hr[0]                 # simulation wiring word, see docs/02-io-list.md
    plant.comp_block = bool(word & 1)
    plant.sg1 = bool(word & 2)
    plant.sg2 = bool(word & 4)
    plant.dim14a = bool(word & 8)
    for i, key in enumerate(("wb1", "wb2")):
        if devs[key].written and not devs[key].stuck:
            plant.write_wallbox(i, devs[key].hr[0])
        devs[key].written = False

    meter = devs["meter"]
    if not meter.frozen:
        p_w = 9_999_000 if meter.bad else plant.p_grid_kw * 1000
        meter.ir[0:5] = i32_words(p_w) + i32_words(plant.energy_wh) + [2300]
    if not sub.frozen:
        sub.ir[0:4] = i32_words(plant.p_hp_kw * 1000) + i32_words(plant.p_comp_kw * 1000)
    for i, key in enumerate(("wb1", "wb2")):
        dev = devs[key]
        if not dev.frozen:
            dev.ir[0:4] = (i32_words(plant.p_wb_kw[i] * 1000)
                           + [plant.wb_status[i], plant.wb_applied_a[i]])


def status_line(plant):
    t = plant.tod_s
    return (f"{t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}  grid {plant.p_grid_kw:6.1f} kW"
            f"  comp {plant.p_comp_kw:4.1f} ({plant.pressure_bar:.2f} bar)"
            f"  hp {plant.p_hp_kw:4.1f}  wb1 {plant.p_wb_kw[0]:4.1f} ({plant.wb_applied_a[0]} A)"
            f"  wb2 {plant.p_wb_kw[1]:4.1f} ({plant.wb_applied_a[1]} A)"
            f"  block={int(plant.comp_block)} sg={int(plant.sg1)}{int(plant.sg2)}"
            f" dim={int(plant.dim14a)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=BASE_PORT, help="first of four ports")
    ap.add_argument("--speed", type=float, default=1.0, help="plant seconds per real second")
    ap.add_argument("--start", default="07:00", help="plant clock at start, HH:MM")
    ap.add_argument("--print", type=int, default=60, dest="every",
                    help="status line every N plant seconds")
    args = ap.parse_args()

    hh, mm = (int(x) for x in args.start.split(":"))
    plant = Plant(tod_s=hh * 3600 + mm * 60)
    devs = make_devices()
    with LOCK:
        for key in ("wb1", "wb2"):
            devs[key].hr[0] = 16
        sync(plant, devs)
    for i, dev in enumerate(devs.values()):
        srv = Server((args.host, args.port + i), dev)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"{dev.name:<5} on {args.host}:{args.port + i}")

    def tick():
        period = 1.0 / args.speed
        next_t = time.monotonic()
        while True:
            with LOCK:
                plant.step()
                sync(plant, devs)
                if plant.tod_s % args.every == 0:
                    print(status_line(plant))
            next_t += period
            time.sleep(max(0.0, next_t - time.monotonic()))

    threading.Thread(target=tick, daemon=True).start()

    commands = {"off": ("online", False), "on": ("online", True),
                "freeze": ("frozen", True), "run": ("frozen", False),
                "bad": ("bad", True), "good": ("bad", False),
                "stuck": ("stuck", True), "free": ("stuck", False)}
    while True:
        try:
            words = input().split()
        except (EOFError, KeyboardInterrupt):
            return
        if words == ["quit"]:
            return
        if words == ["status"]:
            with LOCK:
                print(status_line(plant))
        elif len(words) == 2 and words[0] in devs and words[1] in commands:
            attr, value = commands[words[1]]
            with LOCK:
                setattr(devs[words[0]], attr, value)
            print(f"{words[0]}: {attr} = {value}")
        else:
            print("unknown command, see the top of modbus_sim.py")


if __name__ == "__main__":
    main()
