# Lastwaechter-S7: web replay

web/index.html replays three simulated days of the Python model in sim/plant.py and sim/peak.py, at limits of 150, 140 and 160 kW. Each day runs once with control off and once with automatic control, as 96 quarter-hour averages. It does not talk to a Siemens PLC, PLCSIM or Modbus devices. Open the file in a browser; it needs no server and loads nothing from the internet. German and English.

Every number on the page comes from the recorded averages. The chart shows the limit; the power flow view shows one interval at a time. The moving dots only show direction. The instantaneous power can be above the limit, because the control works on the 15-minute average.

Files:

- web/build.py: runs the model, writes index.html and web/data.
- web/src: page template, drawing helpers, chart and power flow drawing.
- web/data: tag list (addresses only, the trace has no I/O values), model trace, PLC source order with SHA256 (LF line ends, as in Git) and the acceptance list. The TIA columns say Pending.
- web/test_web.py: fails if the page or the CSV files differ from a fresh model run, or if the shown values break the model's rules.

From the repo root:

```shell
python -B web/build.py --check
python -B -m unittest discover -s web
python -B web/build.py
```

The last line rebuilds the page after a change to the model, the docs or web/src.

## Not done

The SCL in plc/ has not been compiled in TIA Portal. An offline check of the SCL left six warnings open: four Rcv_Timeout references of MB_CLIENT and two unused inputs of Main. PLCSIM, WinCC and the Modbus devices are not tested.
