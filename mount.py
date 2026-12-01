"""Wheelchair mount generator: validate, list presets, render, check STL files, load moment.

Standard library only. All lengths in mm, angles in degrees. Tube axis along Z, accessory side is +X.
The geometry formulas here must match mount.scad.
"""
import argparse
import json
import math
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BANNER = "Wheelchair mount generator. Not a medical device. Not load tested."
LOAD_TEXT = "Not load tested. Check the clamp often. Do not mount anything heavier than this example."
BBOX_TOL = 0.5

# Constants shared with mount.scad.
EAR_X = 10.0       # ear thickness along X
ARM_T = 12.0       # arm thickness along Y
EMBED = 2.0        # accessory overlap into the arm end
WALL_T = 3.0       # wall thickness of the phone and tablet holders
GUSSET = 8.0       # block behind a phone or tablet holder
DRAIN = 10.0       # cup drain hole diameter
BOLTS = {  # hole, nut across flats (+0.3 already added), head, nominal size
    "M4": {"hole": 4.4, "flats": 7.3, "head": 7.0, "size": 4},
    "M5": {"hole": 5.4, "flats": 8.3, "head": 8.5, "size": 5},
    "M6": {"hole": 6.4, "flats": 10.3, "head": 10.0, "size": 6},
}
STD_TUBES = (19.0, 22.2, 25.4, 28.6, 31.8)

# key: (low, high, default); device keys differ by accessory.
COMMON = {
    "tube_diameter": (15.0, 35.0, 22.2), "liner_allowance": (0.0, 3.0, 1.0),
    "clamp_width": (15, 40, 25), "clamp_wall": (3, 8, 5), "clamp_gap": (2, 6, 3),
    "arm_length": (0, 120, 40),
}
ACCESSORY_KEYS = {
    "phone": {"tilt_angle": (0, 60, 20), "device_width": (55, 95, 78), "device_thickness": (7, 16, 11),
              "cradle_lip": (3, 15, 6), "cradle_height": (50, 140, 90)},
    "tablet": {"tilt_angle": (0, 60, 20), "device_width": (140, 280, 180), "device_thickness": (6, 14, 9),
               "cradle_lip": (3, 15, 8)},
    "cup": {"cup_top_diameter": (55, 100, 85), "cup_bottom_diameter": (45, 90, 65),
            "cup_depth": (50, 120, 80), "holder_wall": (2.0, 5.0, 2.4)},
}
CHOICES = {"bolt_size": ("M4", "M5", "M6"), "accessory": ("phone", "cup", "tablet")}
CHOICE_DEFAULTS = {"bolt_size": "M5", "accessory": "cup"}


def defaults(accessory):
    p = {k: v[2] for k, v in COMMON.items()}
    p["bolt_size"] = "M5"
    p["accessory"] = accessory
    p.update({k: v[2] for k, v in ACCESSORY_KEYS[accessory].items()})
    return p


PRESETS = {
    "CUP-22": defaults("cup"),
    "CUP-25": dict(defaults("cup"), tube_diameter=25.4),
    "PHONE-22": defaults("phone"),
    "PHONE-19": dict(defaults("phone"), tube_diameter=19.0, arm_length=0),
    "TABLET-25": dict(defaults("tablet"), tube_diameter=25.4, arm_length=30),
    "PHONE-32": dict(defaults("phone"), tube_diameter=31.8, tilt_angle=45),
}


# ---------- validation ----------

def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate(p):
    """Return (errors, warnings), each a list of 'MNTxxx: text' strings."""
    if not isinstance(p, dict):
        return ["MNT002: the file must hold one JSON object"], []
    errs, warns = [], []
    acc = p.get("accessory")
    acc_ok = acc in CHOICES["accessory"]
    required = dict(COMMON)
    if acc_ok:
        required.update(ACCESSORY_KEYS[acc])
        allowed = set(required) | set(CHOICES)
        other = {k for a, d in ACCESSORY_KEYS.items() if a != acc for k in d} - allowed
        for k in p:
            if k in other:
                errs.append(f"MNT001: key '{k}' belongs to another accessory")
            elif k not in allowed:
                errs.append(f"MNT001: unknown key '{k}'")
    for k in ("accessory", "bolt_size"):
        if k not in p:
            errs.append(f"MNT002: missing key '{k}'")
        elif p[k] not in CHOICES[k]:
            errs.append(f"MNT005: '{k}' must be one of {', '.join(CHOICES[k])}")
    for k, (lo, hi, _) in required.items():
        if k not in p:
            errs.append(f"MNT002: missing key '{k}'")
        elif not _is_number(p[k]):
            errs.append(f"MNT003: '{k}' must be a number")
        elif not lo <= p[k] <= hi:
            errs.append(f"MNT004: '{k}' = {p[k]} is outside {lo}..{hi}")
    if errs:
        return errs, warns
    q = normalize(p)
    errs = derived_checks(q)
    if min(abs(q["tube_diameter"] - t) for t in STD_TUBES) > 0.5:
        warns.append("MNT016: tube diameter is not near a common size; measure your tube with a caliper")
    return errs, warns


def normalize(p):
    return {k: (float(v) if _is_number(v) else v) for k, v in p.items()}


def derived_checks(p):
    """Rules that need valid ranges (MNT010..MNT015). Expects a normalized dict."""
    errs = []
    b = BOLTS[p["bolt_size"]]
    d = derive(p)
    if p["clamp_width"] < b["head"] + 4:
        errs.append(f"MNT010: clamp_width {p['clamp_width']:g} is under {b['head'] + 4:g} (bolt head overhangs the ear)")
    if p["clamp_wall"] < b["hole"] / 2 + 2:
        errs.append(f"MNT011: clamp_wall {p['clamp_wall']:g} is under {b['hole'] / 2 + 2:g} (wall around the bolt is under 2 mm)")
    acc = p["accessory"]
    if acc == "cup" and p["cup_bottom_diameter"] > p["cup_top_diameter"] - 5:
        errs.append("MNT012: cup_bottom_diameter must be at most cup_top_diameter - 5")
    if acc == "phone" and p["cradle_lip"] > p["device_width"] / 4:
        errs.append("MNT013: cradle_lip covers too much of the screen (over device_width / 4)")
    if p["arm_length"] > 3 * d["Do"]:
        errs.append(f"MNT014: arm_length is too long for a plastic clamp; use {3 * d['Do']:.0f} mm or less")
    if acc == "tablet" and p["arm_length"] > 60:
        errs.append("MNT015: arm_length over 60 mm is not allowed for a tablet")
    return errs


# ---------- geometry (must match mount.scad) ----------

def derive(p):
    b = BOLTS[p["bolt_size"]]
    bore = p["tube_diameter"] + 2 * p["liner_allowance"]
    Do = bore + 2 * p["clamp_wall"]
    return {
        "bore": bore, "Do": Do, "R": Do / 2, "Rb": bore / 2,
        "ear_y": bore / 2 + b["hole"] / 2 + 2, "ear_len": b["head"] + 6,
        "nut_depth": 0.8 * b["size"] + 0.5,
        "px": Do / 2 + p["arm_length"] - EMBED,  # pivot x of the accessory
        "pz": -p["clamp_width"] / 2,
    }


def cup_dims(p):
    hw = p["holder_wall"]
    return {"r_top": p["cup_top_diameter"] / 2 + hw, "r_bot": p["cup_bottom_diameter"] / 2 + hw,
            "height": p["cup_depth"] + hw}


def holder_boxes(p):
    """Phone or tablet holder boxes (x0, x1, y0, y1, z0, z1) before the tilt."""
    wi, di = p["device_width"] + 1, p["device_thickness"] + 1
    xf, lip = 2 * WALL_T + di, p["cradle_lip"]
    if p["accessory"] == "phone":
        h, yo = p["cradle_height"], wi / 2 + WALL_T
        return [(0, WALL_T, -yo, yo, 0, h), (0, xf, wi / 2, yo, 0, h), (0, xf, -yo, -wi / 2, 0, h),
                (0, xf, -yo, yo, 0, WALL_T),
                (WALL_T + di, xf, wi / 2 - lip, wi / 2, 0, h), (WALL_T + di, xf, -wi / 2, -wi / 2 + lip, 0, h)]
    yh, h = p["device_width"] / 4, WALL_T + lip
    return [(0, xf, -yh, yh, 0, WALL_T), (0, WALL_T, -yh, yh, 0, h), (WALL_T + di, xf, -yh, yh, 0, h)]


def phone_inner(p):
    """Inner width and depth of the phone U cradle, from the side wall and lip boxes."""
    boxes = holder_boxes(p)
    return boxes[1][2] * 2, boxes[4][0] - boxes[0][1]


def half_depth(p):
    """Half of the accessory size along X, used for the load arm."""
    if p["accessory"] == "cup":
        return cup_dims(p)["r_top"]
    return (2 * WALL_T + p["device_thickness"] + 1) / 2


def _tilted_corners(box, tilt, px, pz):
    a = math.radians(tilt)
    c, s = math.cos(a), math.sin(a)
    x0, x1, y0, y1, z0, z1 = box
    return [(px + x * c + z * s, y, pz - x * s + z * c) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


def expected_bbox(p, part):
    """Return ((xmin, ymin, zmin), (xmax, ymax, zmax)) for part 'a' or 'b'."""
    d = derive(p)
    g, w2 = p["clamp_gap"] / 2, p["clamp_width"] / 2
    R, ey, el = d["R"], d["ear_y"], d["ear_len"]
    ring_y = math.sqrt(R * R - g * g)
    if part == "b":
        pts = [(-R, -ring_y, -w2), (-g, ring_y, w2)]
        for s in (-1, 1):
            pts += [(-(g + EAR_X), s * ey - el / 2, -w2), (-g, s * ey + el / 2, w2)]
        return _bounds(pts)
    pts = [(g, -ring_y, -w2), (R, ring_y, w2)]
    for s in (-1, 1):
        pts += [(g, s * ey - el / 2, -w2), (g + EAR_X, s * ey + el / 2, w2)]
    pts += [(d["Rb"], -ARM_T / 2, -w2), (R + p["arm_length"], ARM_T / 2, w2)]
    if p["accessory"] == "cup":
        c = cup_dims(p)
        pts += [(d["px"], -c["r_top"], w2 - c["height"]), (d["px"] + 2 * c["r_top"], c["r_top"], w2)]
    else:
        pts += [(d["px"], -ARM_T / 2, -w2), (d["px"] + GUSSET, ARM_T / 2, w2)]
        for box in holder_boxes(p):
            pts += _tilted_corners(box, p["tilt_angle"], d["px"], d["pz"])
    return _bounds(pts)


def _bounds(pts):
    return tuple(min(q[i] for q in pts) for i in range(3)), tuple(max(q[i] for q in pts) for i in range(3))


# ---------- load moment ----------

def load_moment(p, mass_g):
    """Moment in N*m at the tube axis for a mass in grams."""
    r = derive(p)["Do"] / 2 + p["arm_length"] + half_depth(p)
    return (mass_g / 1000) * 9.81 * r / 1000


# ---------- STL and PNG checks ----------

def read_stl(path):
    """Return a list of triangles ((x, y, z) * 3) from an ASCII or binary STL file."""
    data = Path(path).read_bytes()
    if len(data) >= 84:
        n = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * n:
            tris = []
            for i in range(n):
                v = struct.unpack_from("<12f", data, 84 + 50 * i)
                tris.append((v[3:6], v[6:9], v[9:12]))
            return tris
    verts = []
    for line in data.decode("ascii", "replace").splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "vertex":
            verts.append(tuple(float(x) for x in parts[1:]))
    return [tuple(verts[i:i + 3]) for i in range(0, len(verts) - 2, 3)]


def stl_stats(tris):
    """Return (bbox_min, bbox_max, volume) of a triangle list."""
    pts = [v for t in tris for v in t]
    lo, hi = _bounds(pts)
    vol = 0.0
    for a, b, c in tris:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return lo, hi, abs(vol) / 6


def check_stl(path, p, part):
    """Return a list of problems; an empty list means the checks pass."""
    try:
        tris = read_stl(path)
    except OSError as e:
        return [f"cannot read {path}: {e}"]
    if not tris:
        return [f"{path} has no triangles"]
    lo, hi, vol = stl_stats(tris)
    problems = []
    exp_lo, exp_hi = expected_bbox(p, part)
    for name, got, exp in (("min", lo, exp_lo), ("max", hi, exp_hi)):
        for axis, g, e in zip("XYZ", got, exp):
            if abs(g - e) > BBOX_TOL:
                problems.append(f"bbox {name} {axis} is {g:.2f}, expected {e:.2f}")
    if vol <= 0:
        problems.append("volume is not above zero")
    return problems


def png_ok(path):
    """True when the file is a PNG with a non-zero size."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return False
    w, h = struct.unpack(">II", data[16:24])
    return w > 0 and h > 0


# ---------- OpenSCAD ----------

INSTALL_HELP = ("OpenSCAD was not found. Install it, then run this command again.\n"
                "  Linux:   sudo apt-get install openscad\n"
                "  Windows: winget install OpenSCAD.OpenSCAD\n"
                "  macOS:   brew install openscad")


def find_openscad():
    exe = shutil.which("openscad") or shutil.which("openscad.exe")
    if exe:
        return exe
    for cand in (r"C:\Program Files\OpenSCAD\openscad.exe", "/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"):
        if Path(cand).exists():
            return cand
    return None


def scad_defines(p, part):
    """-D arguments that set every scad variable for one part."""
    args = []
    for k, v in list(p.items()) + [("part", part)]:
        args += ["-D", f'{k}="{v}"' if isinstance(v, str) else f"{k}={v:g}"]
    return args


def scad_command(exe, p, part, out, png=False):
    cmd = [exe, "-o", str(out)]
    if png:
        cmd += ["--imgsize=800,600", "--camera=0,0,0,60,0,30,500", "--autocenter", "--viewall", "--projection=p"]
    return cmd + scad_defines(p, part) + [str(ROOT / "mount.scad")]


def preset_file_data():
    sets = {}
    for name, p in PRESETS.items():
        sets[name] = {k: (v if isinstance(v, str) else f"{v:g}") for k, v in p.items()}
    return {"parameterSets": sets, "fileFormatVersion": "1"}


def write_presets(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(preset_file_data(), indent=2) + "\n", encoding="utf-8")


# ---------- commands ----------

def cmd_check(args):
    try:
        p = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"cannot read {args.file}: {e}", file=sys.stderr)
        return 2
    errs, warns = validate(p)
    for e in errs:
        print(e)
    if errs:
        return 1
    q = normalize(p)
    d = derive(q)
    print("OK")
    print(f"bore {d['bore']:.1f} mm, clamp OD {d['Do']:.1f} mm, arm {q['arm_length']:g} mm")
    print(f"bolt {q['bolt_size']}: ear center y = +-{d['ear_y']:.2f} mm, nut trap depth {d['nut_depth']:.1f} mm")
    for w in warns:
        print(w)
    return 0


def cmd_presets(args):
    print(BANNER)
    for name, p in PRESETS.items():
        errs, _ = validate(p)
        if errs:
            print(f"{name}: {'; '.join(errs)}")
            return 1
    write_presets(ROOT / "presets" / "mount_presets.json")
    print(f"Wrote presets/mount_presets.json ({len(PRESETS)} synthetic presets, all valid)")
    for name, p in PRESETS.items():
        d = derive(p)
        print(f"  {name}: bore {d['bore']:.1f} mm, clamp OD {d['Do']:.1f} mm, arm {p['arm_length']:g} mm")
    return 0


def cmd_render(args):
    print(BANNER)
    if args.only and args.only not in PRESETS:
        print(f"unknown preset {args.only}", file=sys.stderr)
        return 2
    exe = find_openscad()
    if not exe:
        print(INSTALL_HELP)
        return 0
    print(f"Rendering with {exe}")
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    failed = False
    for name, p in PRESETS.items():
        if args.only and name != args.only:
            continue
        cells = []
        for part in ("a", "b"):
            stl = out / f"{name}_clamp_{part}.stl"
            res = subprocess.run(scad_command(exe, p, part, stl), capture_output=True, text=True)
            problems = [f"openscad exit {res.returncode}: {res.stderr.strip()[-200:]}"] if res.returncode else check_stl(stl, p, part)
            if part == "a" and not problems:
                png = out / f"{name}_iso.png"
                res = subprocess.run(scad_command(exe, p, "a", png, png=True), capture_output=True, text=True)
                if res.returncode or not png_ok(png):
                    problems.append("PNG render failed or is not a valid PNG")
            n = len(read_stl(stl)) if stl.exists() else 0
            cells.append(f"part {part}: {n} triangles, " + ("checks OK" if not problems else "checks FAILED " + "; ".join(problems)))
            failed = failed or bool(problems)
        print(f"  {name} " + " | ".join(cells))
    return 1 if failed else 0


def cmd_load(args):
    print(BANNER)
    if args.preset not in PRESETS:
        print(f"unknown preset {args.preset}", file=sys.stderr)
        return 2
    if not args.mass_g > 0:
        print("--mass-g must be above zero", file=sys.stderr)
        return 2
    m = load_moment(PRESETS[args.preset], args.mass_g)
    print(f"{args.preset} with {args.mass_g:g} g: moment {m:.2f} N*m at the tube axis. {LOAD_TEXT}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mount.py", description="Wheelchair mount generator (not load tested).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="validate a JSON file").add_argument("file")
    sub.add_parser("presets", help="validate presets and write the OpenSCAD set file")
    r = sub.add_parser("render", help="render STL and PNG files with OpenSCAD")
    r.add_argument("--only", metavar="PRESET")
    ld = sub.add_parser("load", help="print the moment at the tube axis")
    ld.add_argument("preset")
    ld.add_argument("--mass-g", type=float, required=True)
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code in (0, None) else 2
    return {"check": cmd_check, "presets": cmd_presets, "render": cmd_render, "load": cmd_load}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
