"""Whisker floor-puck enclosure, parametric model.

Builds a two-part printed enclosure (base and lid) for the Whisker carrier
PCB with a 603040 LiPo cell underneath it.

    python hardware/enclosure/whisker_enclosure.py --out dist/enclosure \
        [--board board.step] [--png]

Coordinate frame (the same as the board's STEP export from KiCad):
    X: 0 .. board width, left to right seen from above
    Y: -board depth .. 0; Y = 0 is the board edge with the USB connector
    Z: 0 is the underside of the PCB; components are above

Every dimension is a field of ``Params``. Lengths are millimetres.
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

from build123d import (
    Align,
    Axis,
    Box,
    Compound,
    Cylinder,
    Part,
    Pos,
    export_step,
    export_stl,
    fillet,
    import_step,
)


@dataclass
class Params:
    # ---- board (hardware/carrier, revision v0.1)
    board_w: float = 56.0
    board_d: float = 35.0
    board_t: float = 1.6
    board_clear: float = 0.4  # gap between board edge and wall

    # ---- space around the board
    bay: float = 0.0  # extra cavity beyond the USB edge; none needed now J1 is under the board
    top_room: float = 10.6  # board top to lid underside (buzzer is 9.5 tall)
    pin_room: float = 2.5  # board underside to battery pocket (pins reach 1.8)

    # ---- battery (603040)
    batt_l: float = 40.0
    batt_w: float = 30.0
    batt_t: float = 6.0
    batt_clear: float = 0.5  # each side
    batt_swell: float = 1.0  # extra height for an ageing cell
    batt_x0: float = 4.0  # pocket corner, in board coordinates
    batt_y0: float = -33.6
    rib_t: float = 1.2
    rib_h: float = 3.0
    # room for the battery plug and the bend in its wires, in front of J1 on
    # the underside of the board: x0, x1, y0, y1, z0, z1
    batt_plug: tuple = (49.3, 55.3, -17.2, -8.2, -5.0, -0.2)
    # the two side-entry input connectors, J2 and J4, which overhang the front
    # edge of the board and pass through the front wall
    inputs_x: tuple = (21.55, 37.95)  # across both connector bodies
    inputs_top: float = 6.1  # connector height above the board
    inputs_clear: float = 0.4  # opening to connector, each side

    # ---- shell
    wall: float = 2.0
    floor: float = 1.6
    lid_t: float = 1.6
    corner_r: float = 3.0
    lip_t: float = 1.2  # lid lip thickness
    lip_h: float = 3.0  # how far the lid lip reaches into the base
    lip_clear: float = 0.15  # lid lip to wall, each side

    # ---- board supports
    ledge: float = 1.2  # shelf under the left and front board edges
    screw_xy: tuple = ((52.0, -4.0), (52.0, -31.0))  # H2, H1 leak contacts
    screw_d: float = 3.4  # M3 clearance
    pillar_d: float = 7.0
    foot_xy: tuple = ((4.0, -4.0), (4.0, -31.0))
    foot_d: float = 6.0
    foot_h: float = 2.5  # match the screw head height so the puck sits level

    # ---- lid retention
    # Right side: the two leak-contact screws carry on up through the lid and
    # take a second nut in a recess on top.
    nut_h: float = 2.4  # M3 nut thickness
    nut_d: float = 6.4  # M3 nut across corners
    lid_hole_d: float = 4.0  # loose, so the lid can swing down over the screw ends
    nut_recess_d: float = 7.0
    lid_boss_d: float = 8.4
    # Left side: a tongue on the lid lip hooks into a pocket in the wall.
    hook_y: tuple = (-23.5, -11.5)
    hook_reach: float = 1.0  # how far the tongue enters the wall
    hook_h: float = 1.4
    hook_clear: float = 0.3
    # Ridges on the left wall that the board's left edge slides under: y ranges
    hold_y: tuple = ((-31.0, -25.5), (-9.5, -4.0))
    hold_gap: float = 0.3  # ridge to board top
    hold_reach: float = 0.6  # how far the ridge overhangs the board edge
    hold_h: float = 1.2

    # ---- openings
    usb_x: float = 10.5  # module centre line
    usb_w: float = 13.0  # wide enough for a USB-C plug overmould
    usb_z0: float = 3.3  # bottom of the opening, above board underside
    qwiic: bool = True
    qwiic_y: float = -17.5
    qwiic_w: float = 7.0
    qwiic_z: tuple = (1.2, 5.6)
    vent_x: tuple = (41.0, 43.5, 46.0)  # by the SHT40
    vent_w: float = 1.5
    vent_z: tuple = (2.5, 7.5)
    buzzer_xy: tuple = (40.0, -17.5)
    buzzer_hole_d: float = 1.6
    buzzer_ring_r: float = 3.0

    # ---- derived
    @property
    def batt_pocket_h(self) -> float:
        return self.batt_t + self.batt_swell

    @property
    def z_floor(self) -> float:  # inside surface of the floor
        return -(self.pin_room + self.batt_pocket_h)

    @property
    def z_bottom(self) -> float:  # outside surface of the floor
        return self.z_floor - self.floor

    @property
    def z_rim(self) -> float:  # top of the base walls, underside of the lid
        return self.board_t + self.top_room

    @property
    def cavity(self) -> tuple:  # x0, x1, y0, y1
        c = self.board_clear
        return (-c, self.board_w + c, -self.board_d - c, self.bay + c)

    @property
    def outer(self) -> tuple:
        x0, x1, y0, y1 = self.cavity
        w = self.wall
        return (x0 - w, x1 + w, y0 - w, y1 + w)


def box(x0, x1, y0, y1, z0, z1) -> Part:
    """Axis-aligned box from two corners."""
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=Align.MIN)


def rounded_box(x0, x1, y0, y1, z0, z1, r) -> Part:
    b = box(x0, x1, y0, y1, z0, z1)
    return fillet(b.edges().filter_by(Axis.Z), r) if r > 0 else b


def cyl(x, y, z0, z1, d) -> Part:
    return Pos(x, y, z0) * Cylinder(d / 2, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def wall_openings(p: Params, margin: float = 0.0) -> list:
    """Solids to cut from the walls. ``margin`` widens them for the lid lip."""
    ox0, ox1, oy0, oy1 = p.outer
    cx0, cx1, cy0, cy1 = p.cavity
    top = p.z_rim + 1.0
    m = margin
    cuts = [
        # USB: open to the rim so the plug overmould can pass
        box(p.usb_x - p.usb_w / 2 - m, p.usb_x + p.usb_w / 2 + m, cy1 - 2 * m - 0.01, oy1 + 0.01, p.usb_z0, top),
        # the input connectors: a slot open to the rim, so the board can be
        # lowered in with the connectors already on it
        box(p.inputs_x[0] - p.inputs_clear - m, p.inputs_x[1] + p.inputs_clear + m, oy0 - 0.01, cy0 + 2 * m + 0.01,
            p.board_t - p.inputs_clear, top),
    ]
    if margin == 0.0:
        if p.qwiic:
            cuts.append(box(cx1 - 0.01, ox1 + 0.01, p.qwiic_y - p.qwiic_w / 2, p.qwiic_y + p.qwiic_w / 2, *p.qwiic_z))
        for vx in p.vent_x:
            cuts.append(box(vx - p.vent_w / 2, vx + p.vent_w / 2, oy0 - 0.01, cy0 + 0.01, *p.vent_z))
    return cuts


def make_base(p: Params) -> Part:
    ox0, ox1, oy0, oy1 = p.outer
    cx0, cx1, cy0, cy1 = p.cavity
    zf, zb, zr = p.z_floor, p.z_bottom, p.z_rim

    shell = rounded_box(ox0, ox1, oy0, oy1, zb, zr, p.corner_r)
    shell -= rounded_box(cx0, cx1, cy0, cy1, zf, zr + 1, max(p.corner_r - p.wall, 0.5))

    # shelves the board rests on: left edge and front edge
    shell += box(cx0, p.ledge, cy0, 0.0, zf, 0.0)
    shell += box(cx0, cx1, cy0, -p.board_d + p.ledge, zf, 0.0)

    # pillars under the two leak-contact screws, and the feet opposite them
    for x, y in p.screw_xy:
        shell += cyl(x, y, zf, 0.0, p.pillar_d)
    for x, y in p.foot_xy:
        shell += cyl(x, y, zb - p.foot_h, zb, p.foot_d)

    # battery pocket ribs: left, right, and back with a gap for the leads
    bx0, by0 = p.batt_x0, p.batt_y0
    bx1 = bx0 + p.batt_l + 2 * p.batt_clear
    by1 = by0 + p.batt_w + 2 * p.batt_clear
    t, h = p.rib_t, p.rib_h
    shell += box(bx0 - t, bx0, by0, by1, zf, zf + h)
    shell += box(bx1, bx1 + t, by0, by1, zf, zf + h)
    gap = 12.0
    mid = (bx0 + bx1) / 2
    shell += box(bx0 - t, mid - gap / 2, by1, by1 + t, zf, zf + h)
    shell += box(mid + gap / 2, bx1 + t, by1, by1 + t, zf, zf + h)

    # ridges on the left wall, just above the board, that hold its left edge down
    for y0, y1 in p.hold_y:
        shell += box(cx0 - 0.01, p.hold_reach, y0, y1, p.board_t + p.hold_gap, p.board_t + p.hold_gap + p.hold_h)

    # pocket in the left wall for the lid's hook
    hk = p.hook_clear
    shell -= box(cx0 - p.hook_reach - 0.15, cx0 + 0.01, p.hook_y[0] - hk - 0.2, p.hook_y[1] + hk + 0.2,
                 zr - p.lip_h - hk, zr - p.lip_h + p.hook_h + hk)

    # screw holes through pillar and floor
    for x, y in p.screw_xy:
        shell -= cyl(x, y, zb - 1, 1.0, p.screw_d)
    for cut in wall_openings(p):
        shell -= cut
    return shell


def make_lid(p: Params) -> Part:
    ox0, ox1, oy0, oy1 = p.outer
    cx0, cx1, cy0, cy1 = p.cavity
    zr = p.z_rim
    c, t = p.lip_clear, p.lip_t

    lid = rounded_box(ox0, ox1, oy0, oy1, zr, zr + p.lid_t, p.corner_r)
    r_in = max(p.corner_r - p.wall - c, 0.5)
    lip = rounded_box(cx0 + c, cx1 - c, cy0 + c, cy1 - c, zr - p.lip_h, zr, r_in)
    lip -= rounded_box(cx0 + c + t, cx1 - c - t, cy0 + c + t, cy1 - c - t, zr - p.lip_h - 1, zr + 1, max(r_in - t, 0.2))
    for cut in wall_openings(p, margin=c + t):
        lip -= cut
    lid += lip

    # a tab that fills the connector slot above the connectors
    lid += box(p.inputs_x[0] - p.inputs_clear + 0.2, p.inputs_x[1] + p.inputs_clear - 0.2, oy0, cy0,
               p.board_t + p.inputs_top + p.inputs_clear, zr + 0.01)

    # hook: a tongue at the bottom of the left lip, reaching into the wall
    lid += box(cx0 + c - p.hook_reach, cx0 + c + 0.01, p.hook_y[0], p.hook_y[1], zr - p.lip_h, zr - p.lip_h + p.hook_h)
    # bosses, holes and nut recesses for the two screws
    recess_floor = zr + p.lid_t - (p.nut_h + 0.2)
    for x, y in p.screw_xy:
        lid += cyl(x, y, recess_floor - p.lid_t, zr + 0.01, p.lid_boss_d)
    for x, y in p.screw_xy:
        lid -= cyl(x, y, recess_floor - p.lid_t - 1, zr + p.lid_t + 1, p.lid_hole_d)
        lid -= cyl(x, y, recess_floor, zr + p.lid_t + 1, p.nut_recess_d)

    # sound holes above the buzzer
    bx, by = p.buzzer_xy
    holes = [(bx, by)] + [
        (bx + p.buzzer_ring_r * math.cos(math.radians(a)), by + p.buzzer_ring_r * math.sin(math.radians(a)))
        for a in range(0, 360, 60)
    ]
    for x, y in holes:
        lid -= cyl(x, y, zr - 1, zr + p.lid_t + 1, p.buzzer_hole_d)
    return lid


def contents(p: Params) -> dict:
    """Stand-ins for parts that have no 3D model in the board export."""
    zt = p.board_t
    bx0, by0 = p.batt_x0 + p.batt_clear, p.batt_y0 + p.batt_clear
    return {
        # Pro Micro module on 2.54 mm headers: spacer, board, tallest parts
        "module": box(1.5, 19.5, -34.0, -1.0, zt, zt + 2.54 + 1.6 + 3.2),
        "battery": box(bx0, bx0 + p.batt_l, by0, by0 + p.batt_w, p.z_floor, p.z_floor + p.batt_t),
        "battery plug": box(*p.batt_plug),
        **hardware(p),
    }


def hardware(p: Params) -> dict:
    """The two M3 screws and their nuts."""
    out = {}
    recess_floor = p.z_rim + p.lid_t - (p.nut_h + 0.2)
    for i, (x, y) in enumerate(p.screw_xy, 1):
        out[f"screw {i}"] = cyl(x, y, p.z_bottom - p.foot_h, recess_floor + p.nut_h, 3.0)
        out[f"board nut {i}"] = cyl(x, y, p.board_t, p.board_t + p.nut_h, p.nut_d) - cyl(x, y, p.board_t - 1, p.board_t + p.nut_h + 1, 3.0)
        out[f"lid nut {i}"] = cyl(x, y, recess_floor, recess_floor + p.nut_h, p.nut_d) - cyl(x, y, recess_floor - 1, recess_floor + p.nut_h + 1, 3.0)
    return out


def screw_length(p: Params) -> float:
    """Length needed under the head: floor underside to the top of the lid nut."""
    return (p.z_rim + p.lid_t - 0.2) - p.z_bottom


def load_board(path: Path, p: Params):
    """Load the board STEP and move it into the model's frame."""
    board = import_step(str(path))
    pcb = [s for s in board.leaves if "PCB" in str(s.label)] if hasattr(board, "leaves") else []
    ref = pcb[0].bounding_box() if pcb else board.bounding_box()
    return Pos(-ref.min.X, -ref.max.Y, -ref.min.Z) * board


def overlap(a, b) -> float:
    """Volume shared by ``a`` and ``b``, in mm3.

    ``b`` may be an assembly. Each of its solids is tested on its own,
    because intersecting with a nested assembly as a whole returns nothing.
    """
    total = 0.0
    for solid in b.solids():
        common = a & solid
        if common is not None:
            total += sum(s.volume for s in common.solids())
    return total


def check(p: Params, base: Part, lid: Part, board=None) -> list:
    """Return a list of problems; empty means the checks passed."""
    problems = []
    for name, part in (("base", base), ("lid", lid)):
        if not part.is_valid:
            problems.append(f"{name}: geometry is not a valid solid")
        if len(part.solids()) != 1:
            problems.append(f"{name}: expected one solid, got {len(part.solids())}")
    if overlap(base, lid) > 0.5:
        problems.append(f"base and lid overlap by {overlap(base, lid):.1f} mm3")

    items = dict(contents(p))
    if board is not None:
        items["board"] = board
        # the PCB itself is the widest solid; the input connectors overhang it
        pcb = max(board.solids(), key=lambda q: q.bounding_box().size.X * q.bounding_box().size.Y).bounding_box()
        bb = board.bounding_box()
        cx0, cx1, cy0, cy1 = p.cavity
        inside = (pcb.min.X >= cx0 and pcb.max.X <= cx1 and pcb.min.Y >= cy0 and pcb.max.Y <= cy1
                  and bb.min.Z >= p.z_floor and bb.max.Z <= p.z_rim)
        if not inside:
            problems.append(
                "board does not lie inside the cavity: "
                f"x[{pcb.min.X:.1f},{pcb.max.X:.1f}] y[{pcb.min.Y:.1f},{pcb.max.Y:.1f}] z[{bb.min.Z:.1f},{bb.max.Z:.1f}]")
        if abs(pcb.size.X - p.board_w) > 0.2 or abs(pcb.size.Y - p.board_d) > 0.2:
            problems.append(
                f"board is {pcb.size.X:.1f} x {pcb.size.Y:.1f} mm; "
                f"the model expects {p.board_w} x {p.board_d}")
    for iname, item in items.items():
        for pname, part in (("base", base), ("lid", lid)):
            v = overlap(part, item)
            if v > 0.5:
                problems.append(f"{iname} collides with {pname}: {v:.1f} mm3")

    # the battery must sit below the board's pins
    if p.pin_room < 2.0:
        problems.append("pin_room is under 2 mm: board pins reach 1.8 mm below the board")
    return problems


def render_png(parts: dict, path: Path, views=((28, -62), (28, 118)), size=(760, 620)) -> None:
    """Shaded preview with correct hidden-surface removal (a small z-buffer).

    ``parts`` maps a name to ``(shape, rgb)``. Each view is ``(elevation,
    azimuth)`` in degrees; the views are placed side by side.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    meshes = []
    for part, colour in parts.values():
        verts, tris = part.tessellate(0.1, 0.25)
        v = np.array([(q.X, q.Y, q.Z) for q in verts])
        meshes.append((v[np.array(tris)], np.array(colour)))
    allv = np.concatenate([m.reshape(-1, 3) for m, _ in meshes])
    centre = (allv.min(0) + allv.max(0)) / 2
    radius = np.linalg.norm(allv - centre, axis=1).max()
    w, h = size
    scale = 0.47 * min(w, h) / radius
    light = np.array([-0.35, 0.45, 0.82])
    light = light / np.linalg.norm(light)

    panels = []
    for elev, azim in views:
        a, e = np.radians(azim), np.radians(elev)
        # camera axes: right, up, toward the viewer
        fwd = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
        right = np.cross([0, 0, 1], fwd)
        right = right / np.linalg.norm(right)
        up = np.cross(fwd, right)
        rot = np.stack([right, up, fwd])
        img = np.ones((h, w, 3))
        zbuf = np.full((h, w), -np.inf)
        for tri, colour in meshes:
            q = (tri - centre) @ rot.T
            n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
            n = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
            shade = 0.3 + 0.7 * np.abs(n @ light)
            px = q[:, :, 0] * scale + w / 2
            py = h / 2 - q[:, :, 1] * scale
            for k in range(len(q)):
                x, y, z = px[k], py[k], q[k, :, 2]
                x0, x1 = int(max(np.floor(x.min()), 0)), int(min(np.ceil(x.max()), w - 1))
                y0, y1 = int(max(np.floor(y.min()), 0)), int(min(np.ceil(y.max()), h - 1))
                if x1 < x0 or y1 < y0:
                    continue
                d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
                if abs(d) < 1e-9:
                    continue
                gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
                l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
                l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
                l2 = 1 - l0 - l1
                depth = l0 * z[0] + l1 * z[1] + l2 * z[2]
                sub = zbuf[y0:y1 + 1, x0:x1 + 1]
                hit = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & (depth > sub)
                sub[hit] = depth[hit]
                img[y0:y1 + 1, x0:x1 + 1][hit] = np.clip(colour * shade[k], 0, 1)
        panels.append(img)
    plt.imsave(path, np.concatenate(panels, axis=1))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("dist/enclosure"))
    ap.add_argument("--board", type=Path, help="board STEP file from KiCad, for the fit check")
    ap.add_argument("--png", action="store_true", help="also write preview images")
    args = ap.parse_args()

    p = Params()
    base, lid = make_base(p), make_lid(p)
    board = load_board(args.board, p) if args.board else None

    args.out.mkdir(parents=True, exist_ok=True)
    for name, part in (("base", base), ("lid", lid)):
        export_step(part, str(args.out / f"whisker-enclosure-{name}.step"))
        export_stl(part, str(args.out / f"whisker-enclosure-{name}.stl"))

    ox0, ox1, oy0, oy1 = p.outer
    print(f"outer size: {ox1 - ox0:.1f} x {oy1 - oy0:.1f} x {p.z_rim + p.lid_t - p.z_bottom:.1f} mm "
          f"(plus {p.foot_h:.1f} mm feet)")
    print(f"screws: M3, at least {screw_length(p):.1f} mm under the head")
    print(f"base volume: {base.volume / 1000:.1f} cm3, lid volume: {lid.volume / 1000:.1f} cm3")

    if args.png:
        grey, lid_grey = (0.78, 0.78, 0.8), (0.62, 0.66, 0.74)
        blue, green, orange = (0.35, 0.55, 0.9), (0.2, 0.6, 0.3), (0.95, 0.62, 0.2)
        inside = {"base": (base, grey)}
        for name, item in contents(p).items():
            steel = (0.55, 0.55, 0.6)
            colour = orange if name.startswith("battery") else steel if ("screw" in name or "nut" in name) else blue
            inside[name] = (item, colour)
        if board is not None:
            inside["board"] = (board, green)
        render_png(inside, args.out / "whisker-enclosure-open.png", views=((38, -62), (38, 118)))
        closed = {"base": (base, grey), "lid": (lid, lid_grey)}
        for name, item in hardware(p).items():
            closed[name] = (item, (0.55, 0.55, 0.6))
        render_png(closed, args.out / "whisker-enclosure-closed.png")
        render_png({"lid": (lid, lid_grey)}, args.out / "whisker-enclosure-lid.png", views=((-35, -62), (-35, 118)))
        render_png({"base": (base, grey)}, args.out / "whisker-enclosure-base.png", views=((62, -62), (-38, -62)))

    problems = check(p, base, lid, board)
    if board is None:
        print("note: no board STEP given; fit was checked against stand-in solids only")
    for msg in problems:
        print("FAIL:", msg)
    if not problems:
        print("checks passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
