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
| USB opening | Wall at the USB edge | 13 mm wide and open to the rim, so a plug's body can pass through to the module, which sits 8 mm inside |
| Plug bay | 8 mm of space beyond the USB edge | Room for the USB plug and for the battery lead to reach J1 |
| Battery pocket | Floor, under the PCB | Ribs locate the cell; 1 mm spare height for swelling |
| Board supports | Shelves under the left and front edges, pillars under H1 and H2 | The two M3 screws clamp the board to the pillars |
| Feet | Under the left side | Same height as the screw heads, so the puck sits level |
| Qwiic opening | Right wall at J3 | Set `qwiic = False` to close it |
| Probe cable notch | Front wall at the rim | For the remote probe lead from J2 |
| Vents | Front wall by the SHT40 | Three slots |
| Sound holes | Lid above the buzzer | |

## Assembly

1. Plug the battery into J1 while the board is still outside the base.
   J1 opens sideways at the board edge, and once the board is in place
   there is only 8.5 mm between its mouth and the wall, which is not
   enough to insert the plug.
2. Put the battery in the pocket with its lead in the plug bay, and lower
   the board onto the shelves and pillars above it.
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
- There is 2.5 mm between the board's underside and the battery pocket,
  and the board's pins reach 1.8 mm. Cover the top of the cell with
  insulating tape.
- Screw length: about 16 mm (floor underside to above the board, plus a
  nut). Check against the printed part.
