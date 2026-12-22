"""Records three simulated days of the Python plant and peak logic and writes the replay page.

python -B web/build.py          writes web/index.html and web/data/*.csv
python -B web/build.py --check  fails if any of them differs from a fresh run

The page only replays the recorded 15-minute averages. Addresses come from
docs/02-io-list.md (checked against the SCL).
"""
import csv
import hashlib
import inspect
import io
import json
import math
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent
ROOT = WEB.parent
NAME = 'Lastwaechter-S7'
sys.path.insert(0, str(ROOT / 'sim'))
import plant  # noqa: E402

peak = plant.peak
LIMITS = (150, 140, 160)  # kW; 150 is the default in peak.Params


def csv_text(rows):
    out = io.StringIO()
    csv.writer(out, delimiter=';', lineterminator='\n').writerows(rows)
    return out.getvalue()


def tags():
    """Tag list from docs/02-io-list.md; every DI_/DQ_/AI_ symbol in plc/ must be in it."""
    entries = {}
    for line in (ROOT / 'docs/02-io-list.md').read_text(encoding='utf-8-sig').splitlines():
        cells = [c.strip() for c in line.split('|')]
        if len(cells) < 4 or not re.fullmatch(r'[IQ](?:W\d+|\d+\.[0-7])', cells[1]) or cells[2] in ('', '-'):
            continue
        addr, name, comment = cells[1:4]
        if name in entries or addr in [a for a, _ in entries.values()]:
            raise ValueError('Duplicate in io list: ' + line)
        entries[name] = (addr, comment)
    scl = '\n'.join(f.read_text(encoding='utf-8-sig') for f in sorted((ROOT / 'plc').glob('*.*')))
    symbols = set(re.findall(r'"((?:DI|DQ|AI)_\w+)"', scl))
    if symbols != set(entries):
        raise ValueError(f'io list and SCL differ: {sorted(symbols ^ set(entries))}')
    return [[n, 'Int' if a.startswith('IW') else 'Bool', '%' + a, c] for n, (a, c) in entries.items()]


def sources():
    # Hash with LF line ends, as stored in Git, so the sums match on every checkout.
    return [[NAME, i, f.name, hashlib.sha256(f.read_bytes().replace(b'\r\n', b'\n')).hexdigest(), 'Pending', 'Pending']
            for i, f in enumerate(sorted((ROOT / 'plc').glob('*.*')), 1)]


def record(limit):
    """One day per mode; frame = [off kW, auto kW, shed events, over limit: 1 off, 2 automatic, 3 both]."""
    par = peak.Params(limit_kw=limit)
    off, auto = plant.run_day(peak.MODE_OFF, par), plant.run_day(peak.MODE_AUTO, par)
    if [r['index'] for r in off] != list(range(96)) or [r['index'] for r in auto] != list(range(96)):
        raise ValueError('day is not 96 quarter hours')
    return [[round(x['p_avg_kw'], 3), round(y['p_avg_kw'], 3), y['shed_events'],
             (x['p_avg_kw'] > limit) + 2 * (y['p_avg_kw'] > limit)] for x, y in zip(off, auto)]


def de(x, d):
    return f'{x:.{d}f}'.replace('.', ',')


def build():
    tag_rows = tags()
    dim_s = inspect.signature(plant.run_day).parameters['dim_from_s'].default
    dim_at = dim_s // 900
    clock = [plant.hhmm(i) for i in range(97)]
    clock[96] = '24:00'
    scenarios, accept = [], []
    trace = [['Limit_kW', 'Start', 'Off_kW', 'Auto_kW', 'Shed_events']]
    for limit in LIMITS:
        frames = record(limit)
        top_off = max(range(96), key=lambda i: frames[i][0])
        top_auto = max(range(96), key=lambda i: frames[i][1])
        p_off, p_auto, sheds = frames[top_off][0], frames[top_auto][1], sum(f[2] for f in frames)
        hint = [f'Grenzwert {limit} kW für den 15-Minuten-Mittelwert. Höchster Mittelwert ohne Regelung {de(p_off, 2)} kW um {clock[top_off]}, '
                f'mit Automatik {de(p_auto, 2)} kW um {clock[top_auto]}. {sheds} Lastabwürfe am Tag.',
                f'Limit {limit} kW for the 15-minute average. Highest average with control off {p_off:.2f} kW at {clock[top_off]}, '
                f'with automatic control {p_auto:.2f} kW at {clock[top_auto]}. {sheds} shed events in the day.']
        first = next((i for i, f in enumerate(frames) if f[2]), None)
        events = sorted([[i, label] for i, label in [
            (first, ['Erster Abwurf', 'First shed']), (dim_at, [f'{clock[dim_at]} §14a-Dimmen', f'{clock[dim_at]} §14a dimming']),
            (top_off, ['Spitze ohne Regelung', 'Peak, control off']), (top_auto, ['Spitze Automatik', 'Peak, automatic'])] if i is not None])
        scenarios.append(dict(name=[f'Grenzwert {limit} kW', f'Limit {limit} kW'], limit=limit, hint=hint, events=events, frames=frames))
        accept.append([f'Limit {limit} kW', f'96 intervals, highest average off {p_off:.3f} kW, automatic {p_auto:.3f} kW, {sheds} shed events'])
        trace += [[limit, clock[i], *f[:3]] for i, f in enumerate(frames)]
    top = max(f[0] for s in scenarios for f in s['frames'])
    page = dict(
        name=NAME, frameMs=200, ioIndex=None, tags=tag_rows, scenarios=scenarios, clock=clock,
        ymax=20 * math.ceil(top / 20 + .5),
        files=[f'data/{NAME}-tags.csv', f'data/{NAME}-trace.csv'],
        views=[['Tageskurve', 'Daily chart'], ['Leistungsfluss', 'Power flow']],
        title=['Lastspitzen im Tagesverlauf', 'Peak demand over one day'],
        lead=['Wiedergabe von drei simulierten Tagen aus dem Python-Modell (sim/plant.py, sim/peak.py), je ohne Regelung und mit Automatik. '
              'Keine Verbindung zu einer echten Siemens-SPS oder zu Modbus-Geräten.',
              'Replay of three simulated days from the Python model (sim/plant.py, sim/peak.py), each with control off and with automatic control. '
              'No connection to a real Siemens PLC or to Modbus devices.'],
        ioNote=['Adressen aus docs/02-io-list.md, gegen die SCL-Quellen in plc/ geprüft. Der Verlauf enthält nur 15-Minuten-Mittelwerte.',
                'Addresses from docs/02-io-list.md, checked against the SCL sources in plc/. The trace holds 15-minute averages only.'],
        note=['Erstellt mit web/build.py. Die Momentanleistung kann über dem Grenzwert liegen, geregelt wird der 15-Minuten-Mittelwert. '
              'Die SCL-Quellen sind noch nicht in TIA Portal übersetzt.',
              'Built by web/build.py. The instantaneous power can be above the limit; the control works on the 15-minute average. '
              'The SCL sources have not been compiled in TIA Portal yet.'])
    src = WEB / 'src'
    data = json.dumps(page, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    html = ((src / 'template.html').read_text(encoding='utf-8').replace('@TITLE@', NAME)
            .replace('@GEOMETRY@', (src / 'geometry.js').read_text(encoding='utf-8'))
            .replace('@SCENE@', (src / 'scene.js').read_text(encoding='utf-8'))
            .replace('@PAGE@', data))
    out = WEB / 'data'
    return {
        WEB / 'index.html': html,
        out / f'{NAME}-tags.csv': csv_text([['Name', 'Data type', 'Logical address', 'Comment']] + tag_rows),
        out / f'{NAME}-trace.csv': csv_text(trace),
        out / 'Source-order.csv': csv_text([['Project', 'Order', 'File', 'SHA256 (LF)', 'TIA import', 'Compiled']] + sources()),
        out / 'Acceptance.csv': csv_text([['Project', 'Test', 'Model result', 'TIA result', 'Evidence']]
                                         + [[NAME, *a, 'Pending', ''] for a in accept]),
    }


def stale(files):
    return [p.relative_to(ROOT).as_posix() for p, text in files.items()
            if not p.exists() or p.read_text(encoding='utf-8-sig') != text]


if __name__ == '__main__':
    files = build()
    if '--check' in sys.argv:
        if stale(files):
            sys.exit('Out of date, run python -B web/build.py: ' + ', '.join(stale(files)))
        print(NAME, 'page and data match the model')
    else:
        for path, text in files.items():
            path.write_text(text, encoding='utf-8-sig' if path.suffix == '.csv' else 'utf-8', newline='\n')
        print('Wrote', ', '.join(p.relative_to(ROOT).as_posix() for p in files))
