# Whisker enclosure

A two-part printed enclosure for the Whisker carrier: a base that holds a
603040 LiPo cell under the PCB, and a push-fit lid. It is a floor puck: the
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
| Board supports | Shelves under the left and front edges, pillars under H1 and H2 | The two M3 screws clamp the board to the pillars |
| Feet | Under the left side | Same height as the screw heads, so the puck sits level |
| Qwiic opening | Right wall at J3 | Set `qwiic = False` to close it |
| Probe cable notch | Front wall at the rim | For the remote probe lead from J2 |
| Vents | Front wall by the SHT40 | Three slots |
| Sound holes | Lid above the buzzer | |

## Assembly

1. With the board outside the base, plug the battery into J1 on the
   underside of the board.
2. Put the battery in the pocket with its lead at the right-hand end, and
   lower the board onto the shelves and pillars above it, folding the
   spare lead into the space between the pillars.
3. Fit an M3 screw up through each hole in the base and through the board,
   with a nut on top of the board. The nut makes the electrical contact
   with the pad; the screw head is the leak contact.
4. Press the lid on.

## Known limitations

- The Pro Micro module and the battery are simple blocks in the fit check,
  because neither has a 3D model. The module's height assumes it is mounted
  on 2.54 mm pin headers.
- The screw holes in the floor are not sealed. Water deeper than the floor
  thickness can enter around the screws and through the vents and openings.
- The lid is held by friction only, and nothing presses the left side of
  the board down.
- To unplug the battery, the two screws come out and the board lifts out.
- The space kept clear for the battery plug is an estimate; the plug's
  size has not been checked against a real part.
- There is 2.5 mm between the board's underside and the battery pocket,
  and the board's pins reach 1.8 mm. Cover the top of the cell with
  insulating tape.
- Screw length: about 16 mm (floor underside to above the board, plus a
  nut). Check against the printed part.
