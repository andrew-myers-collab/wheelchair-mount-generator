// Wheelchair mount: two-part tube clamp with an arm and a phone, cup, or tablet holder.
// OpenSCAD 2021.01. Lengths in mm, angles in degrees. Tube axis along Z, accessory on +X.
// Not a medical device. Not load tested. The formulas must match mount.py.

part = "a";                 // "a" = half with arm and accessory, "b" = half with nut traps
tube_diameter = 22.2;
liner_allowance = 1.0;
clamp_width = 25;
clamp_wall = 5;
clamp_gap = 3;
bolt_size = "M5";           // M4, M5, M6
arm_length = 40;
accessory = "cup";          // phone, cup, tablet
tilt_angle = 20;
device_width = 78;
device_thickness = 11;
cradle_lip = 6;
cradle_height = 90;
cup_top_diameter = 85;
cup_bottom_diameter = 65;
cup_depth = 80;
holder_wall = 2.4;

$fn = 64;                   // keep a multiple of 4 so the bounding box stays exact

// Constants shared with mount.py.
EAR_X = 10;
ARM_T = 12;
EMBED = 2;
WALL_T = 3;
GUSSET = 8;
DRAIN = 10;

function pick(a, b, c) = bolt_size == "M4" ? a : (bolt_size == "M5" ? b : c);
hole = pick(4.4, 5.4, 6.4);
flats = pick(7.3, 8.3, 10.3);
head = pick(7.0, 8.5, 10.0);
nominal = pick(4, 5, 6);
nut_depth = 0.8 * nominal + 0.5;

bore = tube_diameter + 2 * liner_allowance;
Rb = bore / 2;
R = Rb + clamp_wall;
ear_y = Rb + hole / 2 + 2;
ear_len = head + 6;
px = R + arm_length - EMBED;
pz = -clamp_width / 2;

module box(b) {
    translate([b[0], b[2], b[4]]) cube([b[1] - b[0], b[3] - b[2], b[5] - b[4]]);
}

// Half ring on one side of the split plane. side = 1 for x > gap/2, -1 for x < -gap/2.
module ring_half(side) {
    intersection() {
        cylinder(r = R, h = clamp_width, center = true);
        translate([side * (clamp_gap / 2 + 500), 0, 0]) cube([1000, 1000, clamp_width + 2], center = true);
    }
}

module ears(side) {
    for (s = [-1, 1])
        translate([side * (clamp_gap / 2 + EAR_X / 2), s * ear_y, 0])
            cube([EAR_X, ear_len, clamp_width], center = true);
}

module bolt_holes() {
    for (s = [-1, 1])
        translate([0, s * ear_y, 0]) rotate([0, 90, 0])
            cylinder(d = hole, h = 2 * (clamp_gap / 2 + EAR_X) + 2, center = true);
}

module nut_traps() {
    for (s = [-1, 1])
        translate([-(clamp_gap / 2 + EAR_X), s * ear_y, 0]) rotate([0, 90, 0])
            cylinder(d = flats / cos(30), h = 2 * nut_depth, center = true, $fn = 6);
}

module arm() {
    translate([(Rb + R + arm_length) / 2, 0, 0])
        cube([R + arm_length - Rb, ARM_T, clamp_width], center = true);
}

// Cup: truncated cone shell, top rim level with the clamp top, drain hole in the floor.
cup_r_top = cup_top_diameter / 2 + holder_wall;
cup_r_bot = cup_bottom_diameter / 2 + holder_wall;
cup_h = cup_depth + holder_wall;
cup_x = px + cup_r_top;
cup_z = clamp_width / 2 - cup_h;

module cup_solid() {
    translate([cup_x, 0, cup_z]) cylinder(r1 = cup_r_bot, r2 = cup_r_top, h = cup_h);
}

module cup_cuts() {
    ri1 = cup_bottom_diameter / 2;
    ri2 = cup_top_diameter / 2;
    slope = (ri2 - ri1) / cup_depth;
    translate([cup_x, 0, cup_z + holder_wall]) cylinder(r1 = ri1, r2 = ri2 + slope, h = cup_depth + 1);
    translate([cup_x, 0, cup_z - 1]) cylinder(d = DRAIN, h = holder_wall + 2);
}

// Phone cradle or tablet ledge boxes: [x0, x1, y0, y1, z0, z1] before the tilt.
function holder_boxes() =
    let (wi = device_width + 1, di = device_thickness + 1, xf = 2 * WALL_T + di)
    accessory == "phone" ?
        let (h = cradle_height, yo = wi / 2 + WALL_T) [
            [0, WALL_T, -yo, yo, 0, h],
            [0, xf, wi / 2, yo, 0, h],
            [0, xf, -yo, -wi / 2, 0, h],
            [0, xf, -yo, yo, 0, WALL_T],
            [WALL_T + di, xf, wi / 2 - cradle_lip, wi / 2, 0, h],
            [WALL_T + di, xf, -wi / 2, -wi / 2 + cradle_lip, 0, h]
        ]
    :
        let (yh = device_width / 4, h = WALL_T + cradle_lip) [
            [0, xf, -yh, yh, 0, WALL_T],
            [0, WALL_T, -yh, yh, 0, h],
            [WALL_T + di, xf, -yh, yh, 0, h]
        ];

module holder() {
    translate([px, 0, pz]) rotate([0, tilt_angle, 0])
        for (b = holder_boxes()) box(b);
    translate([px, -ARM_T / 2, -clamp_width / 2]) cube([GUSSET, ARM_T, clamp_width]);
}

module part_a() {
    difference() {
        union() {
            ring_half(1);
            ears(1);
            arm();
            if (accessory == "cup") cup_solid(); else holder();
        }
        cylinder(r = Rb, h = clamp_width + 2, center = true);
        bolt_holes();
        if (accessory == "cup") cup_cuts();
    }
}

module part_b() {
    difference() {
        union() {
            ring_half(-1);
            ears(-1);
        }
        cylinder(r = Rb, h = clamp_width + 2, center = true);
        bolt_holes();
        nut_traps();
    }
}

if (part == "a") part_a(); else part_b();
