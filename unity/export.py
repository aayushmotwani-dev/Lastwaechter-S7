"""Writes three simulated days of sim/plant.py (limits 150, 140 and 160 kW)
as Assets/Resources/run0.csv to run2.csv for the Unity replay.

    python unity/export.py

One row every 10 simulated seconds from 00:00:00. The column names are the
field names of Station.Frame, and every load is read by its name, so no value
can end up in the wrong field. Flags (shed, limited, forced) are the PLC's
after that second's cycle; the plant applies them in the next second, so a
load can still draw power in the row where it is shed.
"""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'sim'))
import peak   # noqa: E402
import plant  # noqa: E402

LIMITS = (150, 140, 160)
COLUMNS = ['t', 'grid', 'pred', 'avg', 'peak', 'limit', 'pressure', 'comp', 'hp', 'wb1', 'wb2',
           'ev1', 'ev2', 'wb1A', 'wb2A', 'dim', 'shedComp', 'shedHp', 'shedWb1', 'shedWb2',
           'limWb1', 'limWb2', 'forceComp']


def rows(limit):
    seconds = []
    day = plant.run_day(peak.MODE_AUTO, peak.Params(limit_kw=limit), seconds=seconds)
    closed = {r['index']: r['p_avg_kw'] for r in day}
    out, top = [], 0.0
    for s in seconds[59:-1:10]:          # seconds[59] is 00:00:00
        t = s['t']
        top = max([top] + [p for i, p in closed.items() if (i + 1) * 900 <= t])
        L = s['loads']                   # name: (shed, limited, force_on, p_act_kw)
        comp, hp, wb1, wb2 = L['Compressor'], L['Heat pump'], L['Wallbox 1'], L['Wallbox 2']
        avg = s['e_kwh'] * 3600 / s['elapsed_s'] if s['elapsed_s'] else s['pred_kw']
        out.append([t, round(s['p_kw'], 2), round(s['pred_kw'], 2), round(avg, 2), round(top, 2),
                    limit, round(s['pressure_bar'], 2), comp[3], hp[3], round(wb1[3], 2),
                    round(wb2[3], 2), *s['wb_status'], *s['wb_a'], int(s['dim']),
                    int(comp[0]), int(hp[0]), int(wb1[0]), int(wb2[0]), int(wb1[1]), int(wb2[1]),
                    int(comp[2])])
    assert len(out) == 8640 and out[0][0] == 0
    return out


if __name__ == '__main__':
    for n, limit in enumerate(LIMITS):
        path = ROOT / 'unity' / 'Assets' / 'Resources' / f'run{n}.csv'
        with open(path, 'w', newline='') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(COLUMNS)
            w.writerows(rows(limit))
        print(path.name, limit, 'kW')
