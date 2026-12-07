# Whisker enclosure

A two-part printed enclosure for the Whisker carrier: a base that holds a
603040 LiPo cell under the PCB, and a lid held by a hook and two screws.
It is a floor puck: the
two M3 leak-contact screws pass through the base and stand on the floor.

Status: first draft, modelled against carrier v0.1. Nothing has been
printed or test-fitted yet.

## Build

```
python3 -m venv .venv
.venv/bin/pip install -r hardware/enclosure/requirements.txt
scripts/build-enclosure.sh
```

This exports the board's 3D model from KiCad, builds the enclosure, checks
the fit, and writes to `dist/enclosure/`:

- `whisker-enclosure-base.stl`, `whisker-enclosure-lid.stl` for slicing
- the same parts as STEP
- `whisker-enclosure-open.png`, `-closed.png`, `-base.png` previews

The script fails if the base or lid collides with the board, its
components, the battery or the module, or if the board does not fit inside
the cavity.

## Changing the design

Every dimension is a field of `Params` at the top of
`whisker_enclosure.py`, in millimetres. Change a value and rebuild. The
model shares the board's coordinate frame: X runs along the long edge, Y is
0 at the USB edge and negative into the board, Z is 0 at the underside of
the PCB.

## Layout

| Feature | Where | Notes |
|---|---|---|
| USB opening | Wall at the USB edge | 13 mm wide and open to the rim. It is sized for the body of a USB-C plug, not just its metal tip, because the plug has to pass through the 2 mm wall to seat fully |
| Battery pocket | Floor, under the PCB | Ribs locate the cell; 1 mm spare height for swelling |
| Battery plug space | Under the right-hand end of the board, between the screw pillars | J1 is on the underside of the board there, opening towards H2. The fit check keeps 9 mm clear in front of it for the plug and its wires |
| Board supports | Shelves under the left and front edges, pillars under H1 and H2 | The two M3 screws clamp the board to the pillars. Two ridges on the left wall sit just above the board and hold its left edge down |
| Feet | Under the left side | Same height as the screw heads, so the puck sits level |
| Qwiic opening | Right wall at J3 | Set `qwiic = False` to close it |
| Probe cable notch | Front wall at the rim | 8 mm wide, for the leads from J2 and J4 |
| Vents | Front wall by the SHT40 | Three slots |
| Sound holes | Lid above the buzzer | |
| Lid hook | Left edge of the lid | A tongue on the lid's lip reaches 1 mm into a pocket in the left wall |
| Lid screws | Right side of the lid | The two leak-contact screws pass through the lid; a nut sits in a recess on top of each |

## Hardware

- 2 x M3 x 30 mm pan-head screws (the model needs 27.1 mm under the head;
  the spare length stands above the lid nuts)
- 4 x M3 nuts

## Assembly

1. With the board outside the base, plug the battery into J1 on the
   underside of the board.
2. Put the battery in the pocket with its lead at the right-hand end.
3. Tilt the board, slide its left edge under the two ridges on the left
   wall, and lower the right-hand end onto the pillars, folding the spare
   battery lead into the space between them.
4. Fit an M3 screw up through each hole in the base and through the board,
   and tighten a nut down onto the board. The nut makes the electrical
   contact with the pad; the screw head is the leak contact.
5. Hold the lid tilted with its right side raised, push the hook on its
   left edge into the pocket in the left wall, and swing the right side
   down over the two screw ends.
6. Fit a nut in each recess on top of the lid and tighten gently. The lid
   is thin; the nuts only need to stop it lifting.

## Known limitations

- The Pro Micro module and the battery are simple blocks in the fit check,
  because neither has a 3D model. The module's height assumes it is mounted
  on 2.54 mm pin headers.
- The screw holes in the floor are not sealed. Water deeper than the floor
  thickness can enter around the screws and through the vents and openings.
- The hook, its pocket and the swing-down fit of the lid over the screws
  are untested. The clearances (0.3 mm around the hook, 4 mm lid holes for
  3 mm screws) are estimates to tune after a first print.
- The board has to go in tilted, left edge first, to get under the ridges.
- To unplug the battery, the two screws come out and the board lifts out.
- The space kept clear for the battery plug is an estimate; the plug's
  size has not been checked against a real part.
- The lid sits 13 mm above the board so that plugs on J2 and J4, which
  stand upright, have room for their wires to bend over. That figure
  (9.8 mm mated height plus 3 mm) is from memory of the connector's
  datasheet, not measured.
- The lead from J4 has to cross the board to reach the notch in the front
  wall.
- There is 2.5 mm between the board's underside and the battery pocket,
  and the board's pins reach 1.8 mm. Cover the top of the cell with
  insulating tape.
- The screw heads must stand 2.5 mm proud of the floor to match the
  printed feet. Pan heads are close to that; check the screws you buy and
  change `foot_h` to match.
