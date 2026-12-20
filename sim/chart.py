"""Draws the plant.py day as two SVG charts in docs/: day.svg and intervals.svg.

Hand-written SVG, no plotting library. Run: python sim/chart.py
"""
from pathlib import Path

import peak
import plant

OFF_C, AUTO_C, INK, GREY, GRID = "#D55E00", "#0072B2", "#24292f", "#57606a", "#d8dee4"
FONT = "-apple-system, Segoe UI, Helvetica, Arial, sans-serif"
W, LEFT, RIGHT = 960, 64, 936
Y_MAX = 200                     # kW at the top of both plots


def simulate(par):
    """Both modes over the same day: interval records, kW per minute, shed times
    and the per-second dicts of plant.run_day (index = second of the day)."""
    out = {}
    for name, mode in (("off", peak.MODE_OFF), ("auto", peak.MODE_AUTO)):
        seconds = []
        recs = plant.run_day(mode, par, seconds=seconds)
        day = seconds[-86401:-1]            # 00:00:00 to 23:59:59, without the warm-up
        per_min = [sum(s["p_kw"] for s in day[m * 60:(m + 1) * 60]) / 60 for m in range(1440)]
        sheds = [cur["t"] for prev, cur in zip(seconds[-86402:-2], day)
                 if cur["shed_count"] > prev["shed_count"]]
        out[name] = {"recs": sorted(recs, key=lambda r: r["index"]),
                     "per_min": per_min, "sheds": sheds, "seconds": day}
    return out


def x_at(hours):
    return LEFT + (RIGHT - LEFT) * hours / 24


def frame(h, title, subtitle, top, bottom):
    """Card, titles, grid, axes and labels. Returns the parts and the kW-to-y function."""
    def y_at(kw):
        return bottom - (bottom - top) * kw / Y_MAX

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" '
        f'viewBox="0 0 {W} {h}" font-family="{FONT}" fill="{INK}">',
        f"<title>{title}</title>",
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="8" fill="#ffffff" '
        f'stroke="{GRID}"/>',
        f'<text x="24" y="36" font-size="18" font-weight="600">{title}</text>',
        f'<text x="24" y="58" font-size="13" fill="{GREY}">{subtitle}</text>',
    ]
    for kw in range(0, Y_MAX + 1, 50):
        y = y_at(kw)
        if kw:
            parts.append(f'<line x1="{LEFT}" x2="{RIGHT}" y1="{y:.1f}" y2="{y:.1f}" '
                         f'stroke="{GRID}" stroke-width="0.8"/>')
        parts.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" font-size="12" fill="{GREY}" '
                     f'text-anchor="end">{kw}</text>')
    for hr in range(0, 25, 3):
        x = x_at(hr)
        parts.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{bottom}" y2="{bottom + 5}" '
                     f'stroke="{GREY}"/>')
        parts.append(f'<text x="{x:.1f}" y="{bottom + 19}" font-size="12" fill="{GREY}" '
                     f'text-anchor="middle">{hr:02d}:00</text>')
    parts.append(f'<line x1="{LEFT}" x2="{RIGHT}" y1="{bottom}" y2="{bottom}" stroke="{GREY}"/>')
    parts.append(f'<text x="{(LEFT + RIGHT) / 2}" y="{bottom + 40}" font-size="12" '
                 f'fill="{GREY}" text-anchor="middle">Time of day</text>')
    mid = (top + bottom) / 2
    parts.append(f'<text x="20" y="{mid}" font-size="12" fill="{GREY}" text-anchor="middle" '
                 f'transform="rotate(-90 20 {mid})">Grid power (kW)</text>')
    return parts, y_at


def limit_lines(par, y_at, with_target):
    yl = y_at(par.limit_kw)
    parts = [f'<line x1="{LEFT}" x2="{RIGHT}" y1="{yl:.1f}" y2="{yl:.1f}" stroke="{INK}" '
             f'stroke-width="1.2"/>',
             f'<text x="{RIGHT - 4}" y="{yl - 5:.1f}" font-size="12" text-anchor="end">'
             f'limit {par.limit_kw:.0f} kW</text>']
    if with_target:
        target = par.limit_kw - par.margin_kw
        yt = y_at(target)
        parts += [f'<line x1="{LEFT}" x2="{RIGHT}" y1="{yt:.1f}" y2="{yt:.1f}" stroke="{INK}" '
                  f'stroke-width="1" stroke-dasharray="1 3"/>',
                  f'<text x="{RIGHT - 4}" y="{yt + 15:.1f}" font-size="12" text-anchor="end">'
                  f'target {target:.0f} kW</text>']
    return parts


def legend(items, y):
    """items: (svg swatch drawn at x 0-24 around y 0, label). Laid out left to right."""
    parts, x = [], LEFT
    for swatch, label in items:
        parts.append(f'<g transform="translate({x} {y})">{swatch}'
                     f'<text x="30" y="4" font-size="12">{label}</text></g>')
        x += 30 + 6.5 * len(label) + 20    # 6.5 px per character is generous at 12 px
    return parts


def day_svg(data, par):
    off, auto = data["off"], data["auto"]
    top_off = max(r["p_avg_kw"] for r in off["recs"])
    top_auto = max(r["p_avg_kw"] for r in auto["recs"])
    h, top, bottom = 440, 112, 372
    parts, y_at = frame(
        h, f"Peak cut from {top_off:.1f} kW to {top_auto:.1f} kW",
        "Simulated factory day, grid connection, Off (no load manager) vs Auto. "
        "Example values, not measured data.", top, bottom)

    dim0, dim1 = (x_at(10), x_at(10.5))
    parts.insert(5, f'<rect x="{dim0:.1f}" y="{top}" width="{dim1 - dim0:.1f}" '
                    f'height="{bottom - top}" fill="#eaeef2"/>')

    for d, colour, dash in ((off, OFF_C, ' stroke-dasharray="3 2"'), (auto, AUTO_C, "")):
        pts = " ".join(f"{x_at(m / 60):.1f},{y_at(p):.1f}" for m, p in enumerate(d["per_min"]))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="1" '
                     f'stroke-opacity="0.45"{dash}/>')
    for d, colour, dash in ((off, OFF_C, ' stroke-dasharray="7 4"'), (auto, AUTO_C, "")):
        path = []
        for r in d["recs"]:
            x0, x1, y = x_at(r["index"] / 4), x_at((r["index"] + 1) / 4), y_at(r["p_avg_kw"])
            path.append(f"{'M' if not path else 'L'}{x0:.1f} {y:.1f}H{x1:.1f}")
        parts.append(f'<path d="{"".join(path)}" fill="none" stroke="{colour}" '
                     f'stroke-width="2.2"{dash}/>')

    parts += limit_lines(par, y_at, with_target=True)
    for t in auto["sheds"]:
        x = x_at(t / 3600)
        parts.append(f'<line class="shed" x1="{x:.1f}" x2="{x:.1f}" y1="{bottom - 9}" '
                     f'y2="{bottom - 1}" stroke="{AUTO_C}" stroke-width="1.2"/>')

    parts += legend([
        (f'<line x2="24" stroke="{OFF_C}" stroke-width="2.2" stroke-dasharray="7 4"/>', "Off"),
        (f'<line x2="24" stroke="{AUTO_C}" stroke-width="2.2"/>', "Auto"),
        (f'<line x2="24" stroke="{GREY}" stroke-width="1" stroke-opacity="0.6"/>',
         "thin: per minute, thick: 15-min average"),
        ('<rect y="-7" width="24" height="14" fill="#eaeef2"/>', "§14a dimming"),
        (f'<line x1="12" x2="12" y1="-5" y2="5" stroke="{AUTO_C}" stroke-width="1.2"/>',
         f"Auto shed event ({len(auto['sheds'])})"),
    ], 86)
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def intervals_svg(data, par):
    over = {k: sum(r["p_avg_kw"] > par.limit_kw for r in d["recs"]) for k, d in data.items()}
    h, top, bottom = 380, 112, 312
    parts, y_at = frame(
        h, f"Quarter hours over the limit: Off {over['off']}, Auto {over['auto']}",
        "15-min average per interval, same simulated day. Example values, not measured data.",
        top, bottom)
    slot = (RIGHT - LEFT) / 96
    bar = (slot - 2) / 2
    for d, colour, opacity, shift in ((data["off"], OFF_C, "0.45", 1),
                                      (data["auto"], AUTO_C, "1", 1 + bar)):
        for r in d["recs"]:
            y = y_at(r["p_avg_kw"])
            parts.append(f'<rect class="bar" x="{LEFT + r["index"] * slot + shift:.2f}" '
                         f'y="{y:.1f}" width="{bar:.2f}" height="{bottom - y:.1f}" '
                         f'fill="{colour}" fill-opacity="{opacity}"/>')
    parts += limit_lines(par, y_at, with_target=False)
    parts += legend([
        (f'<rect y="-7" width="24" height="14" fill="{OFF_C}" fill-opacity="0.45"/>',
         "Off (left bar)"),
        (f'<rect y="-7" width="24" height="14" fill="{AUTO_C}"/>', "Auto (right bar)"),
    ], 86)
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write(out_dir):
    par = peak.Params()
    data = simulate(par)
    out_dir = Path(out_dir)
    (out_dir / "day.svg").write_text(day_svg(data, par), encoding="utf-8")
    (out_dir / "intervals.svg").write_text(intervals_svg(data, par), encoding="utf-8")
    return data


if __name__ == "__main__":
    docs = Path(__file__).resolve().parent.parent / "docs"
    write(docs)
    print(f"wrote {docs / 'day.svg'} and {docs / 'intervals.svg'}")
