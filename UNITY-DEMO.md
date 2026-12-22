# Lastwaechter Unity demo

A 3D twin of a small plant corner: grid connection and main meter, the Lastwaechter PLC cabinet, a 22 kW air compressor with its tank, a 9 kW heat pump and two 11 kW wallboxes with parked cars. It replays three simulated days recorded from the Python model (sim/plant.py). It is not connected to a Siemens PLC and drives no hardware.

## Run it

Double-click Start-Unity.cmd. The player in LocalDemo runs on its own, without Python.

1. Pick a day in the panel: limit 150, 140 or 160 kW. Playback starts at 07:25, before the first car arrives at 07:30.
2. Pick a view above the 3D area: Overview, Meter, Compressor or Wallboxes.
3. Use the bar at the bottom to pause, change the speed (30x to 1200x) or drag to any time of the day.

The panel puts the quarter hour first: the forecast against the limit, the average so far and the highest closed quarter hour of the day so far. Grid power now is shown smaller, because it jumps with every load. Under Loads each device says what it does: RUN, STANDBY, BLOCKED, SHED, LIMITED or FORCED ON. Abnormal states are yellow and start with a diamond.

In the scene the fans spin while compressor and heat pump draw power, the heat pump fan slower at 4.2 kW. A car is parked while the model says a car is there; its cable and wallbox light glow while it charges. The gauge on the tank shows the air pressure, the meter and the device displays show the values of the row. The three lamps on the PLC cabinet are dim input, load shed and fault. Fan speeds are scaled down so the blades stay visible.

The window opens centred and sized to the screen and can be resized or maximised. The panel text grows with the window height.

The model writes one row every 10 simulated seconds. A load flag acts in the plant one second later, so a row can show a load as shed that still draws its power.

## Live with CODESYS

Start-Live.cmd runs the same player against the CODESYS integrated simulation, one simulated second per exchange. That is still a desktop simulation, not a Siemens PLC. In live mode the twin is the plant: it runs compressor, heat pump and wallboxes from the PLC outputs, and the panel offers limit, extra load, dim input, air leak and meter fault as rows of choices; the current one is dark. The auto demo holds each stage for 30 s; choose By hand to act yourself. The PLC clock runs about five times faster than real time (one exchange is one PLC second), and the panel shows the measured rate.

Alarms F01 to F10 are read from the PLC and shown with the texts of docs/05-hmi.md. While the grid meter is faulty (F01 to F03), forecast, average, reserve and grid power show "--", because the PLC is working with its last good value. F09 stays on after the air leak is stopped until the pressure switch closes again at 6.0 bar; the alarm line says so and shows the pressure. F07 latches; "Acknowledge alarms (I0.2)" clears it and is framed as the next step while F07 is on. The average so far comes from the PLC's running quarter hour. The PLC keeps no day peak, so the twin keeps the highest valid closed quarter hour it has seen since the start of the session.

## Rebuild

1. Model: `blender -b --factory-startup -P unity/plant_fbx.py` (Blender 5.1) writes unity/Assets/Plant/Lastwaechter.fbx and its materials file.
2. Data: `python -B unity/export.py` writes unity/Assets/Resources/run0.csv to run2.csv. The column names are the field names the twin reads; every load is read by its name.
3. Player: open unity in Unity 6000.3.15f1 and choose Twin > Build Windows demo. The scene and Assets/Materials are made again on every build, so change the scripts or plant_fbx.py, not the scene.

## Checks

EditMode tests (Window > General > Test Runner) compare rows with values printed from the Python model and check the load states, the peak and the live snapshot mapping.

`LocalDemo\Lastwaechter.exe -verifyTwin -logFile "%CD%\unity\QA\player.log"` checks three reference rows against the 3D scene (all loads shed at 140 kW, compressor forced on at 150 kW, dimming at 160 kW) and saves unity\QA\view0.png to view2.png. It ends with TWIN PASS.

`LocalDemo\Lastwaechter.exe -recordPreview <folder>` saves a short tour as 30 fps PNG frames.

## Credits

Poly Haven (CC0): HDRI empty_warehouse_01 and texture concrete_floor_03, in unity/Assets/ThirdParty/PolyHaven. The plant model is made by plant_fbx.py; sizes are typical for such devices, not data of a real product.
