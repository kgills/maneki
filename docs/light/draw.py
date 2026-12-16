#!/usr/bin/env python3
"""Draws partial-schematic.svg. Usage: python3 draw.py
Solid black = copper seen in the photos, or confirmed with a meter. Dashed orange = inferred, needs a meter."""
import os
W, H = 1720, 1180
o = []
SEEN, GUESS = '#111', '#c65a00'

def add(s): o.append(s)
def line(x1, y1, x2, y2, g=0):
    add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{GUESS if g else SEEN}" stroke-width="2"' + (' stroke-dasharray="6 4"' if g else '') + '/>')
def text(x, y, s, size=14, a='start', c=SEEN, b=0):
    s = s.replace('&', '&amp;').replace('<', '&lt;')
    add(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{a}" fill="{c}"' + (' font-weight="bold"' if b else '') + f'>{s}</text>')
def box(x, y, w, h):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fffef2" stroke="{SEEN}" stroke-width="2"/>')
def dot(x, y): add(f'<circle cx="{x}" cy="{y}" r="4" fill="{SEEN}"/>')
def net(x, y, s, side='r', g=0):
    """net label; side is where the text sits relative to the wire end"""
    w = 9 * len(s) + 12
    x0 = x if side == 'r' else x - w
    c = GUESS if g else '#0b5394'
    add(f'<rect x="{x0}" y="{y-11}" width="{w}" height="22" rx="4" fill="#eaf2fb" stroke="{c}"/>')
    text(x0 + w / 2, y + 5, s, 13, 'middle', c, 1)
def gnd(x, y, g=0):
    line(x, y, x, y + 10, g)
    for i, w in enumerate((12, 8, 4)): line(x - w, y + 10 + 5 * i, x + w, y + 10 + 5 * i)
def res_v(x, y, name, val):
    """vertical resistor, y..y+50"""
    add(f'<rect x="{x-8}" y="{y}" width="16" height="50" fill="#fff" stroke="{SEEN}" stroke-width="2"/>')
    text(x + 14, y + 22, name, 13, b=1); text(x + 14, y + 38, val, 12)
def res_h(x, y, name, val):
    """horizontal resistor, x..x+60"""
    add(f'<rect x="{x}" y="{y-8}" width="60" height="16" fill="#fff" stroke="{SEEN}" stroke-width="2"/>')
    text(x + 30, y - 13, f'{name} {val}', 12, 'middle', b=1)
def cap_v(x, y, name):
    """vertical capacitor, y..y+20"""
    line(x - 12, y + 7, x + 12, y + 7); line(x - 12, y + 13, x + 12, y + 13)
    line(x, y, x, y + 7); line(x, y + 13, x, y + 20); text(x + 17, y + 15, name, 13, b=1)
def led_v(x, y, name):
    """vertical LED, anode at top, y..y+24"""
    add(f'<path d="M{x-10} {y+3} L{x+10} {y+3} L{x} {y+20} Z" fill="#fff" stroke="{SEEN}" stroke-width="2"/>')
    line(x - 10, y + 21, x + 10, y + 21); line(x, y, x, y + 3); text(x + 17, y + 17, name, 13, b=1)
def title(x, y, s): text(x, y, s, 17, b=1)

add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Helvetica,Arial,sans-serif">')
add(f'<rect width="{W}" height="{H}" fill="#fff"/>')
text(30, 38, 'C010-CCT-V1.4: PARTIAL schematic traced from photos', 24, b=1)
text(30, 62, 'Metered so far: U2 pins 1, 3-6, 8, 10, 11, 13, 14, SW, buttons, R3, R8 and R9. Same net name = connected.', 15)
line(960, 34, 1010, 34); text(1020, 39, 'seen in photos or metered')
line(1230, 34, 1280, 34, 1); text(1290, 39, 'inferred, needs a meter', c=GUESS)

# ---- charger
title(30, 105, 'USB-C charging')
box(30, 130, 110, 190); text(85, 220, 'USB-C', 15, 'middle', b=1)
line(140, 150, 190, 150); net(190, 150, 'VBUS')
for y, r in ((200, 'R6'), (250, 'R5')):
    text(134, y + 5, 'CC', 12, 'end'); line(140, y, 160, y); res_h(160, y, r, '5.1k'); line(220, y, 240, y); gnd(240, y)
line(140, 300, 170, 300); gnd(170, 300)
box(400, 130, 180, 190); text(490, 215, 'U3  "HX-001"', 15, 'middle', b=1); text(490, 235, 'TP4056-type pinout', 13, 'middle')
def pin(x, y, n, lab, side):
    if side == 'l': text(x + 6, y + 5, lab, 12); text(x - 4, y - 4, str(n), 11, 'end')
    else: text(x - 6, y + 5, lab, 12, 'end'); text(x + 4, y - 4, str(n), 11)
pin(400, 150, 4, 'VCC', 'l'); line(340, 150, 400, 150); net(340, 150, 'VBUS', 'l')
pin(400, 180, 8, 'CE', 'l'); line(360, 180, 400, 180); line(360, 150, 360, 180); dot(360, 150)
pin(400, 245, 2, 'PROG', 'l'); line(345, 245, 400, 245); res_v(345, 252, '', ''); text(330, 274, 'R2', 13, 'end', b=1); text(330, 290, '"821"', 12, 'end'); line(345, 245, 345, 252); gnd(345, 302)
pin(400, 300, '1,3', 'TEMP, GND', 'l'); line(380, 300, 400, 300); gnd(380, 300)
pin(580, 150, 5, 'BAT', 'r'); line(580, 150, 630, 150); net(630, 150, 'B+')
pin(580, 250, 7, 'CHRG', 'r'); pin(580, 290, 6, 'STDBY', 'r')
net(690, 200, 'VBUS', 'l'); line(690, 200, 710, 200)
res_h(710, 200, 'R1', '3k'); line(770, 200, 860, 200); dot(800, 200)
line(800, 200, 800, 208); led_v(800, 208, 'RL'); line(800, 230, 800, 250, 1); line(580, 250, 800, 250, 1)
line(860, 200, 860, 248); led_v(860, 248, 'GL'); line(860, 270, 860, 290, 1); line(580, 290, 860, 290, 1)
text(600, 312, 'Traces reach the LEDs under tape; which LED is on which pin is inferred', 12, c=GUESS)
text(30, 352, 'C1 on VBUS. C6 and R13 pads are empty.', 12)

# ---- supply
title(1080, 105, 'Battery and 3.3 V supply')
net(1150, 150, 'B+', 'l'); line(1150, 150, 1240, 150, 1); cap_v(1190, 172, 'C2'); line(1190, 150, 1190, 172, 1); gnd(1190, 192)
box(1240, 130, 130, 70); text(1305, 160, 'U1 "HT33"', 14, 'middle', b=1); text(1305, 180, '3.3 V regulator', 12, 'middle')
line(1305, 200, 1305, 210); gnd(1305, 210)
line(1370, 150, 1480, 150); net(1480, 150, '3V3'); cap_v(1430, 172, 'C3'); line(1430, 150, 1430, 172); dot(1430, 150); gnd(1430, 192)
text(1080, 262, 'B+ and B- solder pads go to the battery. B- = GND.', 12)

# ---- U2
title(600, 420, 'U2: unmarked SOP-14 (Padauk PMS154C / PFS154 pin names)')
box(700, 450, 240, 400)
L = [(1, 'PB5', 'SW_A', 0), (2, 'PB6', None, 0), (3, 'PB7', 'SW_B', 0), (4, 'VDD', '3V3', 0), (5, 'PA7', 'LIGHT', 0), (6, 'PA6', 'PIR', 0), (7, 'PA5', None, 0)]
R = [(14, 'PB2', 'BTN_L', 0), (13, 'PB1', 'BTN_R', 0), (12, 'PB0', None, 0), (11, 'GND', 'gnd', 0), (10, 'PA0', 'GATE_2', 0), (9, 'PA4', None, 0), (8, 'PA3', 'GATE_1', 0)]
ys = [480 + 55 * i for i in range(7)]
for (n, p, nn, g), y in zip(L, ys):
    pin(700, y, n, p, 'l')
    if nn: line(620, y, 700, y, g); net(620, y, nn, 'l', g)
    elif n == 7: line(680, y, 700, y); text(672, y + 5, '? no trace seen', 12, 'end', GUESS)
for (n, p, nn, g), y in zip(R, ys):
    pin(940, y, n, p, 'r')
    if nn == 'gnd': line(940, y, 975, y); gnd(975, y)
    elif nn: line(940, y, 1010, y, g); net(1010, y, nn, 'r', g)
    else: line(940, y, 960, y); text(968, y + 5, '? no trace seen', 12, c=GUESS)
# R12 pull-up, pin 2 to VDD
line(500, 535, 700, 535); res_v(500, 560, 'R12', '1M'); line(500, 535, 500, 560); line(500, 610, 500, 630); net(500, 641, '3V3', 'l')
text(700, 880, 'Pins 7, 9 and 12 may be unused', 13, c=GUESS)

# ---- light sensor
title(30, 420, 'Light sensor')
net(90, 450, '3V3', 'l'); line(90, 450, 130, 450); line(130, 450, 130, 470)
add(f'<rect x="112" y="470" width="36" height="50" fill="#fff" stroke="{SEEN}" stroke-width="2"/>'); text(130, 500, 'LS', 14, 'middle', b=1)
line(130, 520, 130, 560); dot(130, 540); line(130, 540, 200, 540); net(200, 540, 'LIGHT')
res_v(130, 560, 'R9', '820k'); gnd(130, 610)
text(30, 652, 'Lower R9 = needs more light to read "day"', 12, c=GUESS)

# ---- PIR
title(30, 710, 'Motion sensor')
box(120, 735, 130, 100); text(185, 780, 'PIR', 15, 'middle', b=1); text(185, 798, '"HX-001"', 12, 'middle')
line(250, 785, 300, 785); net(300, 785, 'PIR'); net(75, 755, '3V3', 'l', 1); line(75, 755, 120, 755, 1); line(90, 815, 120, 815, 1); gnd(90, 815, 1)
text(30, 862, 'C4 nearby, probably supply filter', 12, c=GUESS)

# ---- slide switch
title(30, 920, 'Slide switch: on / off / motion')
box(120, 945, 110, 120); text(175, 1000, 'SW', 15, 'middle', b=1)
line(230, 965, 420, 965); net(420, 965, 'SW_A'); line(230, 1045, 420, 1045); net(420, 1045, 'SW_B')
res_v(290, 985, 'R10', '1M'); line(290, 965, 290, 985); dot(290, 965)
line(80, 1005, 120, 1005); gnd(80, 1005)
text(335, 1015, 'other end: 3V3 ?', 12, c=GUESS)
res_v(340, 1070, 'R11', '1M'); line(340, 1045, 340, 1070, 1); text(330, 1136, 'other end: 3V3 ?', 12, c=GUESS)
text(30, 1092, 'Left: SW_B to GND', 12); text(30, 1108, 'Middle: both open', 12); text(30, 1124, 'Right: SW_A to GND', 12)

# ---- buttons
title(1180, 420, 'Buttons')
for y, n, l in ((460, 'BTN_L', 'left'), (520, 'BTN_R', 'right')):
    net(1260, y, n, 'l'); line(1260, y, 1300, y); line(1300, y - 12, 1340, y - 12)
    add(f'<circle cx="1303" cy="{y}" r="4" fill="#fff" stroke="{SEEN}" stroke-width="2"/><circle cx="1337" cy="{y}" r="4" fill="#fff" stroke="{SEEN}" stroke-width="2"/>')
    line(1341, y, 1380, y); gnd(1380, y); text(1410, y + 5, l, 13)

# ---- LED channels
title(1080, 630, 'LED channels')
def channel(x, q, rg, rpd, rs, val, gate):
    net(x + 130, 665, 'B+', 'l', 1); line(x + 130, 665, x + 170, 665, 1); line(x + 170, 665, x + 170, 680, 1)
    led_v(x + 170, 680, 'LED strip'); line(x + 170, 702, x + 170, 725)
    res_v(x + 170, 725, '2 x ' + val, 'parallel'); line(x + 170, 775, x + 170, 830)
    box(x + 145, 830, 50, 50); text(x + 170, 860, q, 14, 'middle', b=1)
    text(x + 202, 848, '"3400"', 11) ; text(x + 202, 862, 'N-MOSFET', 11)
    line(x + 170, 880, x + 170, 900); gnd(x + 170, 900)
    net(x + 20, 855, gate, 'l')
    line(x + 20, 855, x + 40, 855); res_h(x + 40, 855, rg, '470'); line(x + 100, 855, x + 145, 855, 1)
    line(x + 120, 855, x + 120, 880, 1); res_v(x + 120, 880, '', ''); text(x + 106, 902, rpd, 13, 'end', b=1); text(x + 106, 918, '51k', 12, 'end'); gnd(x + 120, 930)
channel(1130, 'Q2', 'R3', 'R4', '', '3.9R', 'GATE_2')
channel(1450, 'Q1', 'R8', 'R7', '', '4.3R', 'GATE_1')
text(1080, 985, 'Left connector = Q2, right connector = Q1 (USB at top).', 12)
text(1080, 1003, 'LED strips on B+, resistor-to-gate wiring and MOSFET pinout are inferred.', 12, c=GUESS)
add('</svg>')
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'partial-schematic.svg'), 'w').write('\n'.join(x for x in o if x))
