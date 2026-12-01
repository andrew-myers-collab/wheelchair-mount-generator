"""Tests for mount.py. They need no OpenSCAD."""
import contextlib
import io
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mount

ROOT = Path(mount.__file__).resolve().parent
INVALID = ROOT / "samples" / "invalid"


def sample(name):
    return json.loads((INVALID / f"{name}.json").read_text(encoding="utf-8"))


def ids(items):
    return sorted({s.split(":")[0] for s in items})


def run_main(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = mount.main(argv)
    return code, out.getvalue()


def box_triangles(lo, hi):
    """12 triangles of an axis-aligned box with outward winding."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    c = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    tris = []
    for a, b, d, e in quads:
        tris += [(c[a], c[b], c[d]), (c[a], c[d], c[e])]
    return tris


def write_ascii(path, tris):
    lines = ["solid t"]
    for t in tris:
        lines.append("facet normal 0 0 0\n outer loop")
        lines += [" vertex %r %r %r" % v for v in t]
        lines.append(" endloop\nendfacet")
    lines.append("endsolid t")
    Path(path).write_text("\n".join(lines), encoding="ascii")


def write_binary(path, tris):
    data = b"\0" * 80 + struct.pack("<I", len(tris))
    for t in tris:
        data += struct.pack("<12fH", 0, 0, 0, *t[0], *t[1], *t[2], 0)
    Path(path).write_bytes(data)


def bbox_box(p, part):
    lo, hi = mount.expected_bbox(p, part)
    return box_triangles(lo, hi)


class ValidationTests(unittest.TestCase):
    def test_all_presets_valid(self):
        for name, p in mount.PRESETS.items():
            self.assertEqual(mount.validate(p), ([], []), name)

    def test_mnt001_unknown_key(self):
        errs, _ = mount.validate(dict(mount.PRESETS["CUP-22"], color="red"))
        self.assertEqual(ids(errs), ["MNT001"])

    def test_mnt001_key_of_other_accessory(self):
        errs, _ = mount.validate(dict(mount.PRESETS["CUP-22"], tilt_angle=10))
        self.assertEqual(ids(errs), ["MNT001"])
        self.assertIn("another accessory", errs[0])

    def test_mnt002_missing(self):
        p = dict(mount.PRESETS["CUP-22"])
        del p["clamp_wall"]
        self.assertEqual(ids(mount.validate(p)[0]), ["MNT002"])

    def test_mnt003_not_a_number(self):
        for bad in ("25", True, None, float("nan")):
            errs, _ = mount.validate(dict(mount.PRESETS["CUP-22"], clamp_width=bad))
            self.assertEqual(ids(errs), ["MNT003"], repr(bad))

    def test_mnt004_out_of_range_edges(self):
        p = mount.PRESETS["CUP-22"]
        self.assertEqual(ids(mount.validate(dict(p, tube_diameter=14.9))[0]), ["MNT004"])
        self.assertEqual(ids(mount.validate(dict(p, tube_diameter=35.1))[0]), ["MNT004"])
        self.assertEqual(mount.validate(dict(p, tube_diameter=35.0))[0], [])

    def test_device_ranges_depend_on_accessory(self):
        phone, tablet = mount.PRESETS["PHONE-22"], mount.PRESETS["TABLET-25"]
        self.assertEqual(ids(mount.validate(dict(phone, device_width=180))[0]), ["MNT004"])
        self.assertEqual(ids(mount.validate(dict(tablet, device_width=78))[0]), ["MNT004"])
        self.assertEqual(ids(mount.validate(dict(phone, device_thickness=15))[0]), [])
        self.assertEqual(ids(mount.validate(dict(tablet, device_thickness=15))[0]), ["MNT004"])

    def test_mnt005_choices(self):
        p = mount.PRESETS["CUP-22"]
        self.assertEqual(ids(mount.validate(dict(p, bolt_size="M8"))[0]), ["MNT005"])
        self.assertEqual(ids(mount.validate(dict(p, accessory="plate"))[0]), ["MNT005"])

    def test_mnt010_rule(self):
        # The spec ranges (clamp_width >= 15, head + 4 <= 14) never reach this rule, so call it directly.
        errs = mount.derived_checks(mount.normalize(dict(mount.PRESETS["CUP-22"], clamp_width=12)))
        self.assertEqual(ids(errs), ["MNT010"])

    def test_mnt010_sample_stops_at_range_check(self):
        errs, _ = mount.validate(sample("MNT010"))
        self.assertEqual(ids(errs), ["MNT004"])

    def test_invalid_samples_give_exactly_one_id(self):
        for mnt in ("MNT011", "MNT012", "MNT013", "MNT014", "MNT015"):
            errs, warns = mount.validate(sample(mnt))
            self.assertEqual(ids(errs), [mnt], mnt)
            self.assertEqual(warns, [], mnt)

    def test_mnt016_warning_only(self):
        errs, warns = mount.validate(sample("MNT016"))
        self.assertEqual(errs, [])
        self.assertEqual(ids(warns), ["MNT016"])
        self.assertIn("caliper", warns[0])
        code, out = run_main(["check", str(INVALID / "MNT016.json")])
        self.assertEqual(code, 0)
        self.assertIn("MNT016", out)

    def test_standard_tube_gives_no_warning(self):
        self.assertEqual(mount.validate(dict(mount.PRESETS["CUP-22"], tube_diameter=22.6))[1], [])
        self.assertEqual(ids(mount.validate(dict(mount.PRESETS["CUP-22"], tube_diameter=22.8))[1]), ["MNT016"])

    def test_range_errors_stop_derived_checks(self):
        errs, _ = mount.validate(dict(mount.PRESETS["CUP-22"], clamp_wall=2, bolt_size="M6"))
        self.assertEqual(ids(errs), ["MNT004"])

    def test_cli_check_example_and_errors(self):
        code, out = run_main(["check", str(ROOT / "my_cup.json")])
        self.assertEqual((code, out.splitlines()[0]), (0, "OK"))
        code, out = run_main(["check", str(INVALID / "MNT011.json")])
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("MNT011:"))
        self.assertEqual(run_main(["check", str(ROOT / "nope.json")])[0], 2)


class GeometryTests(unittest.TestCase):
    def test_bore_and_outer_diameter(self):
        d = mount.derive(mount.PRESETS["CUP-22"])
        self.assertAlmostEqual(d["bore"], 24.2)
        self.assertAlmostEqual(d["Do"], 34.2)

    def test_ear_position_and_length(self):
        d = mount.derive(mount.PRESETS["CUP-22"])  # M5: hole 5.4, head 8.5
        self.assertAlmostEqual(d["ear_y"], 12.1 + 2.7 + 2)
        self.assertAlmostEqual(d["ear_len"], 14.5)

    def test_nut_trap_depth_per_bolt(self):
        for size, depth in (("M4", 3.7), ("M5", 4.5), ("M6", 5.3)):
            d = mount.derive(dict(mount.PRESETS["CUP-22"], bolt_size=size))
            self.assertAlmostEqual(d["nut_depth"], depth)

    def test_arm_offset(self):
        d = mount.derive(mount.PRESETS["CUP-22"])
        self.assertAlmostEqual(d["px"], 17.1 + 40 - mount.EMBED)
        d0 = mount.derive(mount.PRESETS["PHONE-19"])  # arm 0: accessory sits on the clamp face
        self.assertAlmostEqual(d0["px"], d0["R"] - mount.EMBED)

    def test_cup_cone(self):
        c = mount.cup_dims(mount.PRESETS["CUP-22"])
        self.assertAlmostEqual(c["r_top"], 44.9)
        self.assertAlmostEqual(c["r_bot"], 34.9)
        self.assertAlmostEqual(c["height"], 82.4)

    def test_phone_u_inner_size(self):
        p = dict(mount.PRESETS["PHONE-22"], device_width=80, device_thickness=9, cradle_lip=5)
        self.assertEqual(mount.phone_inner(p), (81, 10))

    def test_bbox_cup_part_a_by_hand(self):
        lo, hi = mount.expected_bbox(mount.PRESETS["CUP-22"], "a")
        # px = 17.1 + 40 - 2 = 55.1; cup width 2 * 44.9; top at z = 12.5, height 82.4.
        for got, exp in zip(lo + hi, (1.5, -44.9, 12.5 - 82.4, 55.1 + 89.8, 44.9, 12.5)):
            self.assertAlmostEqual(got, exp)

    def test_bbox_part_b_by_hand(self):
        lo, hi = mount.expected_bbox(mount.PRESETS["CUP-22"], "b")
        for got, exp in zip(lo + hi, (-17.1, -24.05, -12.5, -1.5, 24.05, 12.5)):
            self.assertAlmostEqual(got, exp)

    def test_bbox_phone_without_tilt_by_hand(self):
        p = dict(mount.PRESETS["PHONE-22"], tilt_angle=0)
        lo, hi = mount.expected_bbox(p, "a")
        # px 55.1; holder x size 2 * 3 + 12 = 18; y half 39.5 + 3; z from -12.5 to -12.5 + 90.
        for got, exp in zip(lo + hi, (1.5, -42.5, -12.5, 55.1 + 18, 42.5, 77.5)):
            self.assertAlmostEqual(got, exp)

    def test_bbox_phone_tilt_moves_top_toward_plus_x(self):
        flat = mount.expected_bbox(dict(mount.PRESETS["PHONE-22"], tilt_angle=0), "a")
        tilt = mount.expected_bbox(dict(mount.PRESETS["PHONE-22"], tilt_angle=30), "a")
        self.assertAlmostEqual(tilt[1][0], 55.1 + 18 * math.cos(math.radians(30)) + 90 * math.sin(math.radians(30)))
        self.assertGreater(tilt[1][0], flat[1][0])

    def test_bbox_tablet(self):
        p = dict(mount.PRESETS["TABLET-25"], tilt_angle=0)  # arm 30, tube 25.4
        lo, hi = mount.expected_bbox(p, "a")
        # bore 27.4, Do 37.4, R 18.7; px = 18.7 + 30 - 2 = 46.7; ledge half length 180 / 4 = 45.
        self.assertAlmostEqual(hi[0], 46.7 + 2 * 3 + 10)
        self.assertAlmostEqual(hi[1], 45)
        self.assertAlmostEqual(hi[2], 12.5)  # ledge top -12.5 + 11 is below the clamp top

    def test_ears_dominate_ring_in_y(self):
        for p in mount.PRESETS.values():
            d = mount.derive(p)
            self.assertGreater(d["ear_y"] + d["ear_len"] / 2, d["R"])


class LoadTests(unittest.TestCase):
    def test_known_case_by_hand(self):
        # CUP-22: r = 17.1 + 40 + 44.9 = 102 mm; 0.4 kg * 9.81 * 102 / 1000 = 0.400248 N*m
        self.assertAlmostEqual(mount.load_moment(mount.PRESETS["CUP-22"], 400), 0.400248, places=6)

    def test_zero_arm(self):
        p = mount.PRESETS["PHONE-19"]  # Do 31, half depth (6 + 12) / 2 = 9; r = 15.5 + 0 + 9
        self.assertAlmostEqual(mount.load_moment(p, 300), 0.3 * 9.81 * 24.5 / 1000)

    def test_unit_and_warning_text(self):
        code, out = run_main(["load", "CUP-22", "--mass-g", "400"])
        self.assertEqual(code, 0)
        self.assertIn("0.40 N*m at the tube axis", out)
        self.assertIn(mount.LOAD_TEXT, out)

    def test_no_pass_fail_word(self):
        for preset in mount.PRESETS:
            _, out = run_main(["load", preset, "--mass-g", "250"])
            for word in ("safe", "pass", "rated"):
                self.assertNotIn(word, out.lower())
        self.assertEqual(run_main(["load", "NOPE", "--mass-g", "1"])[0], 2)
        self.assertEqual(run_main(["load", "CUP-22", "--mass-g", "0"])[0], 2)


class FileAndStlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def test_preset_file_format(self):
        path = self.dir / "sets.json"
        mount.write_presets(path)
        data = json.loads(path.read_text())
        self.assertEqual(data["fileFormatVersion"], "1")
        self.assertEqual(sorted(data["parameterSets"]), sorted(mount.PRESETS))
        self.assertEqual(data["parameterSets"]["CUP-25"]["tube_diameter"], "25.4")
        self.assertEqual(data["parameterSets"]["CUP-25"]["accessory"], "cup")
        self.assertNotIn("tilt_angle", data["parameterSets"]["CUP-25"])

    def test_committed_preset_file_matches_code(self):
        committed = json.loads((ROOT / "presets" / "mount_presets.json").read_text())
        self.assertEqual(committed, mount.preset_file_data())

    def test_part_a_and_b_commands(self):
        a = mount.scad_command("openscad", mount.PRESETS["CUP-22"], "a", "out/x.stl")
        b = mount.scad_command("openscad", mount.PRESETS["CUP-22"], "b", "out/y.stl")
        self.assertIn('part="a"', a)
        self.assertIn('part="b"', b)
        self.assertIn('accessory="cup"', a)
        self.assertIn("tube_diameter=22.2", a)
        self.assertTrue(a[-1].endswith("mount.scad"))
        png = mount.scad_command("openscad", mount.PRESETS["CUP-22"], "a", "out/x.png", png=True)
        self.assertIn("--autocenter", png)

    def test_read_ascii_and_binary(self):
        tris = box_triangles((0, 0, 0), (2, 3, 4))
        write_ascii(self.dir / "a.stl", tris)
        write_binary(self.dir / "b.stl", tris)
        for name in ("a.stl", "b.stl"):
            got = mount.read_stl(self.dir / name)
            self.assertEqual(len(got), 12)
            lo, hi, vol = mount.stl_stats(got)
            self.assertEqual((lo, hi), ((0, 0, 0), (2, 3, 4)))
            self.assertAlmostEqual(vol, 24)

    def test_bbox_check_passes(self):
        for name in ("CUP-22", "PHONE-32", "TABLET-25"):
            for part in ("a", "b"):
                path = self.dir / f"{name}{part}.stl"
                write_ascii(path, bbox_box(mount.PRESETS[name], part))
                self.assertEqual(mount.check_stl(path, mount.PRESETS[name], part), [], (name, part))

    def test_bbox_check_fails_and_tolerance(self):
        p = mount.PRESETS["CUP-22"]
        lo, hi = mount.expected_bbox(p, "b")
        path = self.dir / "t.stl"
        write_ascii(path, box_triangles(lo, (hi[0], hi[1] + 0.4, hi[2])))
        self.assertEqual(mount.check_stl(path, p, "b"), [])
        write_ascii(path, box_triangles(lo, (hi[0], hi[1] + 0.6, hi[2])))
        self.assertEqual(len(mount.check_stl(path, p, "b")), 1)
        write_ascii(path, [])
        self.assertIn("no triangles", mount.check_stl(path, p, "b")[0])

    def test_png_check(self):
        good = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 8, 6) + b"\0" * 9
        (self.dir / "g.png").write_bytes(good)
        (self.dir / "b.png").write_bytes(b"not a png")
        self.assertTrue(mount.png_ok(self.dir / "g.png"))
        self.assertFalse(mount.png_ok(self.dir / "b.png"))
        self.assertFalse(mount.png_ok(self.dir / "missing.png"))

    def test_render_without_openscad_exits_zero(self):
        with mock.patch.object(mount, "find_openscad", return_value=None):
            code, out = run_main(["render"])
        self.assertEqual(code, 0)
        self.assertIn("Install", out)
        self.assertEqual(run_main(["render", "--only", "NOPE"])[0], 2)

    def test_usage_error_exit_code(self):
        self.assertEqual(run_main(["bogus"])[0], 2)


if __name__ == "__main__":
    unittest.main()
