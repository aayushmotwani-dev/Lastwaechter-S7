import socket
import struct
import threading
import unittest

import modbus_sim as mb
from plant import Plant


def read_pdu(fc, addr, qty):
    return struct.pack(">BHH", fc, addr, qty)


class Pdu(unittest.TestCase):
    def setUp(self):
        self.dev = mb.Device("wb", n_ir=4, n_hr=1, hr_ok=mb.wallbox_ok)
        self.dev.ir[:] = [1, 2, 3, 4]

    def test_read_input_registers(self):
        self.assertEqual(mb.handle_pdu(self.dev, read_pdu(4, 1, 2)),
                         bytes([4, 4, 0, 2, 0, 3]))

    def test_read_holding_registers(self):
        self.dev.hr[0] = 16
        self.assertEqual(mb.handle_pdu(self.dev, read_pdu(3, 0, 1)), bytes([3, 2, 0, 16]))

    def test_write_single(self):
        pdu = struct.pack(">BHH", 6, 0, 10)
        self.assertEqual(mb.handle_pdu(self.dev, pdu), pdu)
        self.assertEqual(self.dev.hr[0], 10)
        self.assertTrue(self.dev.written)

    def test_write_multiple(self):
        pdu = struct.pack(">BHHBH", 16, 0, 1, 2, 0)
        self.assertEqual(mb.handle_pdu(self.dev, pdu), struct.pack(">BHH", 16, 0, 1))
        self.assertEqual(self.dev.hr[0], 0)

    def test_exceptions(self):
        self.assertEqual(mb.handle_pdu(self.dev, bytes([5, 0, 0, 0xFF, 0])), bytes([0x85, 1]))
        self.assertEqual(mb.handle_pdu(self.dev, read_pdu(4, 3, 2)), bytes([0x84, 2]))
        self.assertEqual(mb.handle_pdu(self.dev, read_pdu(4, 0, 0)), bytes([0x84, 3]))
        # a wallbox accepts 0 A (pause) or 6-16 A
        self.assertEqual(mb.handle_pdu(self.dev, struct.pack(">BHH", 6, 0, 5)), bytes([0x86, 3]))
        self.assertEqual(mb.handle_pdu(self.dev, struct.pack(">BHH", 6, 0, 17)), bytes([0x86, 3]))
        # byte count does not match the quantity
        self.assertEqual(mb.handle_pdu(self.dev, struct.pack(">BHHBH", 16, 0, 1, 4, 6)),
                         bytes([0x90, 3]))
        # more than 123 registers in one write
        pdu = struct.pack(">BHHB", 16, 0, 124, 248) + bytes(248)
        self.assertEqual(mb.handle_pdu(self.dev, pdu), bytes([0x90, 3]))
        self.assertEqual(self.dev.hr[0], 0)

    def test_short_frame(self):
        self.assertEqual(mb.handle_pdu(self.dev, bytes([3, 0])), bytes([0x83, 3]))
        self.assertEqual(mb.handle_pdu(self.dev, bytes([16, 0, 0, 0])), bytes([0x90, 3]))

    def test_int32_words(self):
        for value in (0, 1, -1, 160_400, -5_000, 2**31 - 1, -2**31):
            self.assertEqual(mb.words_i32(*mb.i32_words(value)), value)
        self.assertEqual(mb.i32_words(-5000), [0xFFFF, 0xEC78])


class OverTcp(unittest.TestCase):
    """Real sockets on localhost, port chosen by the OS."""

    def setUp(self):
        self.devs = mb.make_devices()
        self.plant = Plant(tod_s=8 * 3600)
        self.plant.step()
        with mb.LOCK:
            mb.sync(self.plant, self.devs)
        self.servers = []
        self.ports = {}
        for key, dev in self.devs.items():
            srv = mb.Server(("127.0.0.1", 0), dev)
            threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
            self.servers.append(srv)
            self.ports[key] = srv.server_address[1]

    def tearDown(self):
        for srv in self.servers:
            srv.shutdown()
            srv.server_close()

    def test_meter_frame(self):
        with socket.create_connection(("127.0.0.1", self.ports["meter"]), timeout=2) as s:
            s.sendall(bytes([0x12, 0x34, 0, 0, 0, 6, 0xFF, 4, 0, 0, 0, 5]))
            resp = mb._recv_exact(s, 9 + 10)
        tid, pid, length, unit, fc, count = struct.unpack(">HHHBBB", resp[:9])
        self.assertEqual((tid, pid, unit, fc, count), (0x1234, 0, 0xFF, 4, 10))
        self.assertEqual(length, len(resp) - 6)
        regs = struct.unpack(">5H", resp[9:])
        self.assertAlmostEqual(mb.words_i32(regs[0], regs[1]) / 1000, self.plant.p_grid_kw,
                               places=2)
        self.assertEqual(mb.words_i32(regs[2], regs[3]), round(self.plant.energy_wh))
        self.assertEqual(regs[4], 2300)

    def test_wallbox_setpoint_reaches_plant(self):
        port = self.ports["wb1"]
        pdu = struct.pack(">BHHBH", 16, 0, 1, 2, 6)
        self.assertEqual(mb.request("127.0.0.1", port, pdu), struct.pack(">BHH", 16, 0, 1))
        self.assertEqual(mb.request("127.0.0.1", port, read_pdu(3, 0, 1)), bytes([3, 2, 0, 6]))
        with mb.LOCK:
            self.plant.step()
            mb.sync(self.plant, self.devs)
            self.plant.step()
        self.assertEqual(self.plant.wb_applied_a[0], 6)

    def test_stuck_wallbox_keeps_old_current(self):
        self.devs["wb1"].stuck = True
        mb.request("127.0.0.1", self.ports["wb1"], struct.pack(">BHH", 6, 0, 6))
        with mb.LOCK:
            mb.sync(self.plant, self.devs)
            self.plant.step()
            mb.sync(self.plant, self.devs)
        resp = mb.request("127.0.0.1", self.ports["wb1"], read_pdu(4, 3, 1))
        self.assertEqual(resp, bytes([4, 2, 0, 16]))     # in use: 16 A, setpoint: 6 A
        self.assertEqual(self.devs["wb1"].hr[0], 6)

    def test_wiring_word(self):
        mb.request("127.0.0.1", self.ports["sub"], struct.pack(">BHH", 6, 0, 0b1011))
        with mb.LOCK:
            mb.sync(self.plant, self.devs)
        self.assertEqual((self.plant.comp_block, self.plant.sg1, self.plant.sg2,
                          self.plant.dim14a), (True, True, False, True))

    def test_offline_device_does_not_answer(self):
        self.devs["meter"].online = False
        with self.assertRaises(socket.timeout):
            mb.request("127.0.0.1", self.ports["meter"], read_pdu(4, 0, 5), timeout=0.3)


if __name__ == "__main__":
    unittest.main()
