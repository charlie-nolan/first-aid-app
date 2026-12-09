# XIAO ESP32-S3 Plus wiring guide (2026-11-29)

Fresh wiring renders for the Plus build, taken from `firmware/main/board.h` (CONFIG_LIB_BOARD_PLUS) and the hardware doc.

| Image | What |
|---|---|
| `*_test1_pins-overview.png` | Both edges, every used pad |
| `*_test2_pins-left-edge.png` | D0 to D6 edge close-up (with D11 to D16 half-hole pads) |
| `*_test3_pins-right-edge.png` | 5V to D7 edge close-up (with D17 to D19 half-hole pads) |
| `*_test4_battery-divider.png` | D16 (GPIO10) battery sense: test first, then 2x 100 kΩ if needed |
| `*_test5_mic.png` | Adafruit #3492 PDM mic: D12 power, D14 DATA, D15 CLK, SEL to GND |
| `*_test6_eink.png` | Waveshare 2.13" V4 HAT: BUSY on D17 |
| `*_test7_buttons.png` | 6 buttons, pin to GND, internal pull-ups |
| `*_test8_lights.png` | White (D18) + IR (D11) bead MOSFETs, warm-white front light (D19) |
| `*_test9_charging-power.png` | Crank chain to 5V, battery + cold cutoff, mesh load switch (D13) |
| `*_test10_breadboard-overview.png` | Whole device on one breadboard |

Notes
- On the Plus the mic is on D14/D15/D12. D4/D5 for the mic was the plain bench board's voice beta only.
- D16 = GPIO10 ("ADC_BAT"). Sources disagree on whether the Plus has its own divider on it; measure D16 with
  the battery on and USB off before adding one. The firmware expects 2:1 (LIB_BAT_DIVIDER_X100 = 200).

Regenerate: `cd src && python3 pins2.py && python3 battery.py && python3 parts.py && python3 power.py && python3 bb.py && node shot.js *.svg` (needs Playwright).

## Solder-level zooms (run 2026-11-29, plus-solder-zoom)
battery pads + divider, mic #3492, crank SS14 bridge + 470 µF + zener, Pololu + supercaps + output SS14,
3 W beads with MOSFET legs, D19 front light (straight off D19 for up to 4 LEDs, through an AO3400 from 3V3 for 5 to 10).
Source: `src/zoom.py`.
