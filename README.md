WARNING: Do not let a mount block the brakes, wheels, controls, or the user's transfer path. A loose or broken mount can drop the device onto the user. This is not a medical device, and it is not load tested.

# wheelchair-mount-generator

[![ci](https://github.com/andrew-myers-collab/wheelchair-mount-generator/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/wheelchair-mount-generator/actions/workflows/ci.yml)

## Problem
Wheelchair users often want a phone, cup, or tablet within reach, but frame tubes differ in diameter and bought mounts may not fit. This project makes a two-part tube clamp with a phone cradle, cup holder, or tablet ledge from a few measurements. `mount.scad` (OpenSCAD 2021.01) builds the parts. `mount.py` (Python standard library only) validates the settings, writes presets, renders and checks the files, and estimates the load moment.

## Quick start
```
python mount.py check my_cup.json      # validate your own settings
python mount.py presets                # validate the 6 presets, write presets/mount_presets.json
python mount.py render                 # needs OpenSCAD; writes out/*.stl and out/*.png
python mount.py load CUP-22 --mass-g 400
python -m unittest discover -s tests -t .
```
Render without Python: `openscad -D 'part="a"' -D 'accessory="cup"' -o a.stl mount.scad`, or open `mount.scad` and `presets/mount_presets.json` in the OpenSCAD customizer.

Real output of `presets` and `load` (run on the author's machine):
```
Wheelchair mount generator. Not a medical device. Not load tested.
Wrote presets/mount_presets.json (6 synthetic presets, all valid)
  CUP-22: bore 24.2 mm, clamp OD 34.2 mm, arm 40 mm
  CUP-25: bore 27.4 mm, clamp OD 37.4 mm, arm 40 mm
  PHONE-22: bore 24.2 mm, clamp OD 34.2 mm, arm 40 mm
  PHONE-19: bore 21.0 mm, clamp OD 31.0 mm, arm 0 mm
  TABLET-25: bore 27.4 mm, clamp OD 37.4 mm, arm 30 mm
  PHONE-32: bore 33.8 mm, clamp OD 43.8 mm, arm 40 mm
CUP-22 with 400 g: moment 0.40 N*m at the tube axis. Not load tested. Check the clamp often. Do not mount anything heavier than this example.
```

## Sample renders from CI
These images and this log come from the `render` job of the GitHub Actions workflow (real OpenSCAD output).

![CUP-22_iso](docs/renders/CUP-22_iso.png)
![CUP-25_iso](docs/renders/CUP-25_iso.png)
![PHONE-19_iso](docs/renders/PHONE-19_iso.png)
![PHONE-22_iso](docs/renders/PHONE-22_iso.png)
![PHONE-32_iso](docs/renders/PHONE-32_iso.png)
![TABLET-25_iso](docs/renders/TABLET-25_iso.png)

```text
Wheelchair mount generator. Not a medical device. Not load tested.
Rendering with /usr/bin/openscad
  CUP-22 part a: 1628 triangles, checks OK | part b: 780 triangles, checks OK
  CUP-25 part a: 1640 triangles, checks OK | part b: 804 triangles, checks OK
  PHONE-22 part a: 784 triangles, checks OK | part b: 780 triangles, checks OK
  PHONE-19 part a: 768 triangles, checks OK | part b: 772 triangles, checks OK
  TABLET-25 part a: 776 triangles, checks OK | part b: 804 triangles, checks OK
  PHONE-32 part a: 816 triangles, checks OK | part b: 820 triangles, checks OK
```

## Parameters
All lengths in mm, angles in degrees. Tube axis along Z, accessory side is +X.

| Parameter | Applies to | Range | Default |
|---|---|---|---|
| tube_diameter | all | 15.0..35.0 | 22.2 |
| liner_allowance | all | 0..3.0 | 1.0 |
| clamp_width | all | 15..40 | 25 |
| clamp_wall | all | 3..8 | 5 |
| clamp_gap | all | 2..6 | 3 |
| bolt_size | all | M4, M5, M6 | M5 |
| arm_length | all | 0..120 | 40 |
| accessory | all | phone, cup, tablet | cup |
| tilt_angle | phone, tablet | 0..60 | 20 |
| device_width | phone, tablet | phone 55..95, tablet 140..280 | 78 / 180 |
| device_thickness | phone, tablet | phone 7..16, tablet 6..14 | 11 / 9 |
| cradle_lip | phone, tablet | 3..15 | 6 / 8 |
| cradle_height | phone | 50..140 | 90 |
| cup_top_diameter | cup | 55..100 | 85 |
| cup_bottom_diameter | cup | 45..90 | 65 |
| cup_depth | cup | 50..120 | 80 |
| holder_wall | cup | 2.0..5.0 | 2.4 |

`check` needs every key of the chosen accessory and rejects keys of other accessories. See `my_cup.json`.

## How to measure a tube
1. Use a caliper on the bare tube, not on tape or paint.
2. Measure the outer diameter at three places and write down the largest value.
3. Enter it as `tube_diameter`. Common sizes are 19.0, 22.2, 25.4, 28.6, and 31.8 mm. `check` warns (MNT016) when your value is not within 0.5 mm of one of them.
4. The bore is `tube_diameter + 2 * liner_allowance`. The liner allowance leaves room for a rubber strip.

## Bolts and nuts
| Bolt | Hole | Nut across flats (+0.3) | Head | Nut trap depth |
|---|---|---|---|---|
| M4 | 4.4 | 7.3 | 7.0 | 3.7 |
| M5 | 5.4 | 8.3 | 8.5 | 4.5 |
| M6 | 6.4 | 10.3 | 10.0 | 5.3 |

Two bolts at +-Y hold the halves together. The bolt axis runs along X. Half b holds the hex nut traps. The widths across flats follow ISO 4032:2023 (8 mm for M5, 10 mm for M6 in the main range, 7 mm for M4 in an annex of that edition). Thread names follow ISO 262:1998. The tool does not check the actual fit of your hardware.

## Load moment rule and why there is no limit
`M = m * 9.81 * r / 1000` in N*m, with m in kg and r in mm. r is the distance from the tube axis to the accessory center: `clamp OD / 2 + arm_length + accessory half depth`. For a cup the half depth is the outer top radius. For a phone or tablet it is half of the holder size along X before the tilt.

The tool prints the number and a plain warning. It gives no pass or fail limit, by design. A print has no tested strength: material, print direction, layer bonding, bolt torque, and tube finish all change the result. A limit from this tool would look like a rating, and this project has no test data to back one. It does not test to the ISO 7176 series.

## Validation
| ID | Rule |
|---|---|
| MNT001 | Unknown key, or key of another accessory |
| MNT002 | Missing key |
| MNT003 | Value is not a number |
| MNT004 | Value out of range |
| MNT005 | Choice not allowed |
| MNT010 | clamp_width < bolt head + 4 (see Limits) |
| MNT011 | clamp_wall < hole / 2 + 2 |
| MNT012 | cup_bottom_diameter > cup_top_diameter - 5 |
| MNT013 | phone: cradle_lip > device_width / 4 |
| MNT014 | arm_length > 3 * clamp OD |
| MNT015 | tablet with arm_length > 60 |
| MNT016 | tube_diameter not within 0.5 of a common size (warning only, exit 0) |

Range checks run first. Rules MNT010 to MNT015 run only when all ranges pass. `samples/invalid/` has one file per rule with only that defect.

Exit codes: 0 OK, 1 validation or render check failed, 2 usage error or unknown preset.

## Design notes
- `render` passes every setting to OpenSCAD with `-D`, so it does not depend on how a given OpenSCAD version reads parameter set files. `presets/mount_presets.json` (set format "1") is for the customizer.
- `mount.py` computes the expected bounding box of each part with the same formulas as `mount.scad`. After a render it reads the STL (ASCII or binary), compares the box with a 0.5 mm tolerance, and checks that the volume is above zero and that the PNG is valid.
- `$fn` is 64 so circle extremes sit exactly on the axes and the bounding box is exact.
- The accessory overlaps the arm end by 2 mm, so the model is one solid. Phone and tablet holders have an extra 8 mm block behind them for the same reason.
- No `minkowski()`, and nothing newer than OpenSCAD 2021.01.

## Limits
- No quick-release or swivel joints, no mounts for controls, trays, or medical equipment, non-round tubes.
- No strength, crash, or load claim. No fit claim for any wheelchair model.
- MNT010 cannot trigger with the ranges in the table: the smallest clamp_width is 15 and the largest bolt head limit is 14. The rule stays in the code and a test calls it directly. `samples/invalid/MNT010.json` stops at MNT004.
- The cup joins the arm along a narrow strip at its rim. With arm_length 0 the accessory sits on a small saddle block. These joints are small. Check them often.
- The SCAD file has not been rendered by the author. The CI `render` job is the first real run. If a bounding box check fails there, fix the SCAD or the Python formula so they agree.
- The load moment ignores the tilt and the accessory joint.

All data is synthetic.

## License
MIT. See `LICENSE`.
