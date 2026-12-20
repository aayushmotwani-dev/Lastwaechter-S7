"""Animated replay of the plant.py day from 05:30 to 13:00: the power curve on
the left, an HMI-style panel of the Auto run on the right.

    python sim/replay.py                                  SVG frames to build/replay/
    python sim/replay.py --chrome CHROME --ffmpeg FFMPEG  also docs/demo.mp4 and demo.gif

Every value comes from plant.run_day; nothing is drawn by hand.
"""
import argparse
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chart
import peak
from chart import AUTO_C, FONT, GREY, GRID, INK, OFF_C

START_S, END_S = 5 * 3600 + 1800, 13 * 3600
FPS = 30
PLAY_S = 23                      # the day at an even speed; ffmpeg adds a 2 s hold
GIF_FROM_S, GIF_LEN_S = 7 * 3600 + 900, 10     # morning peak and the §14a window
W, H = 1920, 1080
ROOT = Path(__file__).resolve().parent.parent
FRAMES = ROOT / "build" / "replay"

# HMI colours (HMI-Style.md): grey for normal, colour only for abnormal states
HMI_BG, HMI_PANEL, HMI_EDGE = "#DCDCDC", "#E8E8E8", "#9A9A9A"
WARN, INFO, ALARM = "#F2C200", "#00A3C4", "#D00000"


def hms(t):
    return f"{t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}"


def frame_times():
    n = FPS * PLAY_S
    last = END_S - 1                 # 12:59:59, so the last interval shows nearly complete
    return [START_S + round(i * (last - START_S) / (n - 1)) for i in range(n)]


def load_rows(rec):
    """(name, kind, state word, detail) per load. kind picks the symbol and colour."""
    bar = rec["pressure_bar"]
    rows = []
    for i, name in enumerate(("Wallbox 1", "Wallbox 2")):
        shed, limited, _, p = rec["loads"][name]
        amps, status = rec["wb_a"][i], rec["wb_status"][i]
        if shed:
            row = ("shed", "SHED", "0 A")
        elif rec["dim"]:
            row = ("limited", "§14a LIMITED", f"{amps} A")
        elif limited:
            row = ("limited", "LIMITED", f"{amps} A")
        elif status == 0:
            row = ("off", "IDLE", "no car")
        elif status == 1:
            row = ("off", "IDLE", "car connected, not charging")
        else:
            row = ("run", "RUN", f"{amps} A, {p:.1f} kW")
        rows.append((f"WB{i + 1}",) + row)
    shed, _, _, p = rec["loads"]["Heat pump"]
    if shed:
        row = ("shed", "SHED", "SG Ready 1:0")
    elif p > 0 and rec["dim"]:
        row = ("limited", "§14a LIMITED", f"{p:.1f} kW")
    elif p > 0:
        row = ("run", "RUN", f"{p:.1f} kW")
    else:
        row = ("off", "IDLE", "no heat demand")
    rows.append(("Heat pump",) + row)
    shed, _, force_on, p = rec["loads"]["Compressor"]
    if force_on:
        row = ("forced", "FORCED ON", f"pressure low, {bar:.1f} bar")
    elif shed:
        row = ("shed", "SHED", f"start blocked, {bar:.1f} bar")
    elif p > 0:
        row = ("run", "RUN", f"{p:.1f} kW, {bar:.1f} bar")
    else:
        row = ("off", "IDLE", f"{bar:.1f} bar")
    rows.append(("Compressor",) + row)
    return rows


def panel_data(rec):
    """What the HMI panel shows at this second of the Auto run."""
    t = rec["t"]
    start = t - rec["elapsed_s"]
    avg = rec["e_kwh"] * 3600 / rec["elapsed_s"] if rec["elapsed_s"] else rec["p_kw"]
    return {"clock": hms(t), "interval": f"{hms(start)[:5]}-{hms(start + 900)[:5]}",
            "avg_kw": avg, "pred_kw": rec["pred_kw"], "dim": rec["dim"],
            "shed_count": rec["shed_count"], "loads": load_rows(rec)}


def x_at(t, left=150, right=1150):
    return left + (right - left) * (t - START_S) / (END_S - START_S)


def y_at(kw, top=250, bottom=880):
    return bottom - (bottom - top) * kw / chart.Y_MAX


def curve_svg(data, par, now):
    top, bottom, left, right = 250, 880, 150, 1150
    p = [f'<rect x="40" y="110" width="1160" height="900" rx="12" fill="#ffffff" '
         f'stroke="{GRID}" stroke-width="2"/>']
    if now > 10 * 3600:
        x0, x1 = x_at(10 * 3600), x_at(min(now, 10 * 3600 + 1800))
        p.append(f'<rect x="{x0:.1f}" y="{top}" width="{x1 - x0:.1f}" height="{bottom - top}" '
                 f'fill="#eaeef2"/>')
    for kw in range(0, chart.Y_MAX + 1, 50):
        y = y_at(kw)
        if kw:
            p.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}" '
                     f'stroke-width="1.5"/>')
        p.append(f'<text x="{left - 14}" y="{y + 9:.1f}" font-size="26" fill="{GREY}" '
                 f'text-anchor="end">{kw}</text>')
    for hr in range(6, 14):
        x = x_at(hr * 3600)
        p.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{bottom}" y2="{bottom + 10}" '
                 f'stroke="{GREY}" stroke-width="2"/>')
        p.append(f'<text x="{x:.1f}" y="{bottom + 40}" font-size="26" fill="{GREY}" '
                 f'text-anchor="middle">{hr:02d}:00</text>')
    p.append(f'<line x1="{left}" x2="{right}" y1="{bottom}" y2="{bottom}" stroke="{GREY}" '
             f'stroke-width="2"/>')
    p.append(f'<text x="{(left + right) / 2}" y="{bottom + 82}" font-size="26" fill="{GREY}" '
             f'text-anchor="middle">Time of day</text>')
    mid = (top + bottom) / 2
    p.append(f'<text x="70" y="{mid}" font-size="26" fill="{GREY}" text-anchor="middle" '
             f'transform="rotate(-90 70 {mid})">Grid power (kW)</text>')

    for d, colour, thin_dash, thick_dash in ((data["off"], OFF_C, "6 4", "14 8"),
                                             (data["auto"], AUTO_C, "", "")):
        pts = " ".join(f"{x_at(m * 60):.1f},{y_at(kw):.1f}"
                       for m, kw in enumerate(d["per_min"]) if START_S <= m * 60 <= now)
        if pts:
            dash = f' stroke-dasharray="{thin_dash}"' if thin_dash else ""
            p.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" '
                     f'stroke-width="2" stroke-opacity="0.45"{dash}/>')
        closed = [r for r in d["recs"] if START_S <= r["index"] * 900
                  and (r["index"] + 1) * 900 <= now]     # START_S is on a quarter hour
        path = "".join(f"{'L' if i else 'M'}{x_at(r['index'] * 900):.1f} "
                       f"{y_at(r['p_avg_kw']):.1f}H{x_at((r['index'] + 1) * 900):.1f}"
                       for i, r in enumerate(closed))
        if path:
            dash = f' stroke-dasharray="{thick_dash}"' if thick_dash else ""
            p.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="5"{dash}/>')

    for kw, label, dash, dy in ((par.limit_kw, f"limit {par.limit_kw:.0f} kW", "", -10),
                                (par.limit_kw - par.margin_kw,
                                 f"target {par.limit_kw - par.margin_kw:.0f} kW", "2 6", 30)):
        y = y_at(kw)
        p.append(f'<line x1="{left}" x2="{right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{INK}" '
                 f'stroke-width="2.5"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")
        p.append(f'<text x="{right - 8}" y="{y + dy:.1f}" font-size="26" '
                 f'text-anchor="end">{label}</text>')
    for t in data["auto"]["sheds"]:
        if START_S <= t <= now:
            x = x_at(t)
            p.append(f'<line class="shed" x1="{x:.1f}" x2="{x:.1f}" y1="{bottom - 22}" '
                     f'y2="{bottom - 2}" stroke="{AUTO_C}" stroke-width="2.5"/>')
    x = x_at(now)
    p.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{bottom}" stroke="{INK}" '
             f'stroke-width="1.5" stroke-opacity="0.6"/>')

    legend = [(f'<line x2="48" stroke="{OFF_C}" stroke-width="5" stroke-dasharray="14 8"/>',
               "Off (no load manager)", 330),
              (f'<line x2="48" stroke="{AUTO_C}" stroke-width="5"/>', "Auto", 140),
              ('<rect y="-14" width="48" height="28" fill="#eaeef2"/>', "§14a dimming", 250),
              (f'<line x1="24" x2="24" y1="-12" y2="12" stroke="{AUTO_C}" stroke-width="2.5"/>',
               "shed event", 200)]
    x = left
    for swatch, label, width in legend:
        p.append(f'<g transform="translate({x} 170)">{swatch}'
                 f'<text x="60" y="9" font-size="26">{label}</text></g>')
        x += width
    p.append(f'<text x="{left}" y="215" font-size="22" fill="{GREY}">'
             f'thin: per minute, thick: 15-min average (drawn when the interval closes)</text>')
    return p


def symbol(kind, x, y):
    """A 26 px square: filled = running, empty = idle, half = limited, cross = shed."""
    s = 26
    box = f'<rect x="{x}" y="{y}" width="{s}" height="{s}" fill="none" stroke="{INK}" ' \
          f'stroke-width="2.5"/>'
    if kind in ("run", "forced"):
        return f'<rect x="{x}" y="{y}" width="{s}" height="{s}" fill="#505050" ' \
               f'stroke="{INK}" stroke-width="2.5"/>'
    if kind == "limited":
        return f'<rect x="{x}" y="{y + s / 2}" width="{s}" height="{s / 2}" fill="#505050"/>' + box
    if kind == "shed":
        return box + f'<path d="M{x} {y}L{x + s} {y + s}M{x + s} {y}L{x} {y + s}" ' \
                     f'stroke="{INK}" stroke-width="2.5"/>'
    return box


def panel_svg(pd, par):
    x0, w = 1240, 640
    p = [f'<rect x="{x0}" y="110" width="{w}" height="900" rx="6" fill="{HMI_PANEL}" '
         f'stroke="{HMI_EDGE}" stroke-width="2"/>',
         f'<rect x="{x0}" y="110" width="{w}" height="64" rx="6" fill="#C8C8C8"/>',
         f'<text x="{x0 + 24}" y="153" font-size="28" font-weight="600">'
         f'LW Overview, mode AUTO</text>',
         f'<text x="{x0 + w - 24}" y="153" font-size="28" text-anchor="end" '
         f'font-variant-numeric="tabular-nums">{pd["clock"]}</text>']

    # 15-min average against the limit, forecast as a marker
    y = 230
    p.append(f'<text x="{x0 + 24}" y="{y}" font-size="26">15-min average, '
             f'interval {pd["interval"]}</text>')
    bx, bw, by, bh = x0 + 24, w - 48, y + 50, 44

    def bxat(kw):
        return bx + bw * min(max(kw, 0), chart.Y_MAX) / chart.Y_MAX

    avg = pd["avg_kw"]
    fill = ALARM if avg > par.limit_kw else WARN if avg > par.limit_kw - par.margin_kw \
        else "#6E6E6E"
    p.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="#ffffff" '
             f'stroke="{HMI_EDGE}" stroke-width="2"/>')
    p.append(f'<rect x="{bx}" y="{by}" width="{bxat(avg) - bx:.1f}" height="{bh}" '
             f'fill="{fill}"/>')
    for kw, dash in ((par.limit_kw, ""), (par.limit_kw - par.margin_kw, ' stroke-dasharray="3 4"')):
        p.append(f'<line x1="{bxat(kw):.1f}" x2="{bxat(kw):.1f}" y1="{by - 8}" '
                 f'y2="{by + bh + 8}" stroke="{INK}" stroke-width="3"{dash}/>')
    px = bxat(pd["pred_kw"])
    p.append(f'<path d="M{px - 11:.1f} {by - 22}L{px + 11:.1f} {by - 22}L{px:.1f} {by - 4}Z" '
             f'fill="{INK}"/>')
    p.append(f'<text x="{bx}" y="{by + bh + 40}" font-size="26">so far '
             f'<tspan font-weight="600">{avg:.1f} kW</tspan></text>')
    p.append(f'<text x="{bx + bw}" y="{by + bh + 40}" font-size="26" text-anchor="end">'
             f'limit {par.limit_kw:.0f} kW, target {par.limit_kw - par.margin_kw:.0f} kW</text>')
    p.append(f'<text x="{bx}" y="{by + bh + 80}" font-size="26">&#9660; forecast at '
             f'{pd["interval"][-5:]}: <tspan font-weight="600">{pd["pred_kw"]:.1f} kW'
             f'</tspan></text>')

    # §14a signal
    y = 470
    if pd["dim"]:
        p.append(f'<rect x="{x0 + 12}" y="{y - 34}" width="{w - 24}" height="48" '
                 f'fill="{INFO}" fill-opacity="0.35"/>')
    p.append(f'<text x="{x0 + 24}" y="{y}" font-size="26">§14a signal</text>')
    p.append(f'<text x="{x0 + 250}" y="{y}" font-size="26" font-weight="600">'
             f'{"ON, dimmed to 4.2 kW" if pd["dim"] else "OFF"}</text>')

    y = 545
    p.append(f'<text x="{x0 + 24}" y="{y}" font-size="22" fill="{GREY}">LOAD</text>')
    p.append(f'<text x="{x0 + 250}" y="{y}" font-size="22" fill="{GREY}">STATE</text>')
    for name, kind, word, detail in pd["loads"]:
        y += 78
        if kind in ("shed", "forced", "limited"):
            colour = INFO if kind == "limited" else WARN
            p.append(f'<rect x="{x0 + 12}" y="{y - 40}" width="{w - 24}" height="72" '
                     f'fill="{colour}" fill-opacity="0.35"/>')
        p.append(symbol(kind, x0 + 24, y - 24))
        p.append(f'<text x="{x0 + 66}" y="{y}" font-size="28">{name}</text>')
        p.append(f'<text x="{x0 + 250}" y="{y - 4}" font-size="28" font-weight="600">'
                 f'{word}</text>')
        p.append(f'<text x="{x0 + 250}" y="{y + 26}" font-size="22" fill="{GREY}">'
                 f'{detail}</text>')

    p.append(f'<line x1="{x0 + 12}" x2="{x0 + w - 12}" y1="{y + 50}" y2="{y + 50}" '
             f'stroke="{HMI_EDGE}" stroke-width="2"/>')
    p.append(f'<text x="{x0 + 24}" y="{y + 100}" font-size="28">Shed events today</text>')
    p.append(f'<text x="{x0 + w - 24}" y="{y + 100}" font-size="34" font-weight="600" '
             f'text-anchor="end">{pd["shed_count"]}</text>')
    return p


def frame_svg(data, par, now):
    rec = data["auto"]["seconds"][now]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="{FONT}" fill="{INK}">',
             f'<rect width="{W}" height="{H}" fill="{HMI_BG}"/>',
             '<text x="40" y="74" font-size="40" font-weight="600">Lastwaechter S7: '
             'peak-load manager on one simulated morning</text>']
    parts += curve_svg(data, par, now)
    parts += panel_svg(panel_data(rec), par)
    parts.append(f'<text x="40" y="1050" font-size="24" fill="{GREY}">Python model of the '
                 f'SCL, simulated day, example values</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write_frames(data, par):
    FRAMES.mkdir(parents=True, exist_ok=True)
    for old in FRAMES.glob("f*.*"):
        old.unlink()
    for i, t in enumerate(frame_times()):
        (FRAMES / f"f{i:04d}.svg").write_text(frame_svg(data, par, t), encoding="utf-8")


def render(chrome, workers=6):
    """One headless Chrome call per frame, several at once, each with its own profile."""
    local = threading.local()

    def shot(svg):
        if not hasattr(local, "profile"):
            local.profile = FRAMES / f"profile-{threading.get_ident()}"
        subprocess.run([chrome, "--headless", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=1", f"--window-size={W},{H}",
                        f"--user-data-dir={local.profile}",
                        f"--screenshot={svg.with_suffix('.png')}", svg.as_uri()],
                       check=True, capture_output=True, timeout=60)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(shot, sorted(FRAMES.glob("f*.svg"))))


def encode(ffmpeg):
    frames = str(FRAMES / "f%04d.png")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", frames,
                    "-vf", "tpad=stop_mode=clone:stop_duration=2", "-c:v", "libx264",
                    "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(ROOT / "docs" / "demo.mp4")], check=True)
    first = min(range(FPS * PLAY_S), key=lambda i: abs(frame_times()[i] - GIF_FROM_S))
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-start_number", str(first), "-i", frames, "-t", str(GIF_LEN_S),
                    "-vf", "fps=12,scale=800:-1:flags=lanczos,split[a][b];"
                           "[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none",
                    str(ROOT / "docs" / "demo.gif")], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chrome", help="chrome.exe or msedge.exe, to render the frames")
    ap.add_argument("--ffmpeg", help="ffmpeg executable, to encode demo.mp4 and demo.gif")
    args = ap.parse_args()
    par = peak.Params()
    t0 = time.monotonic()
    write_frames(chart.simulate(par), par)
    print(f"{FPS * PLAY_S} frames in {FRAMES} ({time.monotonic() - t0:.0f} s)")
    if args.chrome:
        render(args.chrome)
        print(f"rendered ({time.monotonic() - t0:.0f} s)")
    if args.ffmpeg:
        encode(args.ffmpeg)
        print(f"wrote docs/demo.mp4 and docs/demo.gif ({time.monotonic() - t0:.0f} s)")


if __name__ == "__main__":
    main()
