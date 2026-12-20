# MMU3 + Happy Hare Setup Checklist

The recommended path is the Happy Hare installer (`install.sh`, menuconfig: vendor
"Prusa", MMU3), which generates all hardware sections. The snippets below show what
it generates so you can verify or hand-edit. Authoritative sources:
`installer/boards/custom/Kconfig.prusa_mmu3`, `installer/mmu_types/Kconfig.prusa`,
`config/base/mmu.cfg`, `config/base/mmu_hardware.cfg`.

## Prerequisites

- [ ] MMU3 board connected to the Raspberry Pi via USB
- [ ] Einsy (MK3S+) connected via `/dev/serial0`
- [ ] Klipper running and the printer works normally

---

## Step 1: Flash Klipper onto the MMU3 board

See `klipper-on-mmu3-board.md`. Summary:

- `make menuconfig`: AVR, atmega32u4, USB. No bootloader-offset option exists.
- Set a **unique USB serial number** (e.g. `mmu3`) under "Enable extra low-level
  configuration options" -> "USB ids". Otherwise a second atmega32u4 Klipper MCU
  collides (`usb-Klipper_atmega32u4_12345-if00` for both).
- Enter the Caterina bootloader (1200-baud touch while the Prusa firmware runs, or
  RESET), then:

```bash
avrdude -p atmega32u4 -c avr109 -P /dev/ttyACM0 -b 57600 -D -U flash:w:out/klipper.hex:i
```

- [ ] MMU3 MCU appears: `ls /dev/serial/by-id/ | grep Klipper_atmega32u4`

---

## Step 2: Install Happy Hare modules

`install.sh` symlinks everything from `extras/` (including `shift_register.py`) into
Klipper's `klippy/extras/`:

```bash
cd ~/Happy-Hare && bash install.sh
```

No Klipper host patch is required (DIR bit is written via `dir_sr_pin`).

- [ ] `~/klipper/klippy/extras/shift_register.py` is symlinked
- [ ] Klipper is recent enough / includes upstream fix `c096ee21` for the
      `cartesian_stepper_alloc` change (Klipper `f7e0207c4`, Nov 2025)

---

## Step 3: printer.cfg

```ini
[mcu]
serial: /dev/serial0

[mcu mmu]
serial: /dev/serial/by-id/usb-Klipper_atmega32u4_mmu3-if00
```

Omit `restart_method` for the MMU MCU (do not use `arduino`).

- [ ] MMU3 MCU section present

---

## Step 4: Verify the generated hardware config

### 4a: Shift register (in `mmu.cfg`, must precede `[mmu_machine]`)

```ini
[shift_register mmu_sr]
num_registers : 2
data_pin      : mmu:PB5
clock_pin     : mmu:PC7
latch_pin     : mmu:PB6
led_mask      : 0xFF00
```

Bits: 0/1 gear DIR/EN, 2/3 selector DIR/EN, 4/5 idler DIR/EN (enables active low),
6-15 LEDs. The shift register is bitbanged; `CONFIG_WANT_SOFTWARE_SPI` is not needed.

### 4b: Steppers and TMC2130 (hardware SPI)

Names in the generated config are `[mmu_stepper unit0_gear|selector|idler]` with
`tmc2130_unit0_*` driver sections, all with `spi_bus: spi`. Key lines:

```ini
[mmu_stepper unit0_gear]
step_pin    : mmu:PB4
dir_pin     : mmu:PD5       # dummy, real DIR is on the shift register
dir_sr_pin  : mmu_sr:0      # not inverted: positive moves load filament
enable_pin  : !mmu_sr:1

[mmu_stepper unit0_selector]
step_pin    : mmu:PD4
dir_pin     : mmu:PF2       # dummy
dir_sr_pin  : mmu_sr:2
enable_pin  : !mmu_sr:3
endstop_pin : tmc2130_unit0_selector:virtual_endstop

[mmu_stepper unit0_idler]
step_pin    : mmu:PD6
dir_pin     : mmu:PF3       # dummy
dir_sr_pin  : mmu_sr:4      # not inverted: idler homes toward the silicone stop at 0
enable_pin  : !mmu_sr:5
endstop_pin : tmc2130_unit0_idler:virtual_endstop
```

TMC chip selects: gear PC6, selector PD7, idler PB7. DIAG: gear `^!PF4`,
selector `^!PF1`, idler `^!PF0`. Installer defaults: idler `rotation_distance` 40
(not 128), idler 16 microsteps, selector 8 microsteps, StallGuard SGT selector 15 /
idler 10, gear load/unload 25 mm/s @ accel 800.

> **Never** configure TMC SPI as software SPI with `miso: PF6` / `mosi: PB5` /
> `sclk: PC7`: PB5/PC7 are the shift register, PF6 is the FINDA sensor. The TMC bus
> is hardware SPI (PB3 MISO / PB2 MOSI / PB1 SCK, PB0 SS is set as output by Klipper's AVR SPI code, no config needed).

### 4c: Gate sensor

The FINDA on PF6 is configured as the shared exit sensor
(`mmu_shared_exit_switch_pin : mmu:PF6`, not inverted). It needs `CONFIG_WANT_BUTTONS`
in the Klipper MCU build (default `y`).

### 4d: Machine

Generated values: vendor `Prusa`, version `3.0`, 5 gates, linear idler selector
(`extras/mmu/unit/selectors/mmu_linear_idler_selector.py`), no servo, no bypass.

- [ ] Hardware sections generated, selector servo not present

---

## Step 5: Restart and verify

```bash
sudo systemctl restart klipper
tail -f ~/printer_data/logs/klippy.log
```

- [ ] Both MCUs connect (`mcu` and `mmu`)
- [ ] No "Unknown pin" errors for `mmu_sr:N`
- [ ] All three TMC2130 report "Found tmc2130" over SPI

**Wait after connect:** the first shift-register write is deferred ~30 s after
`klippy:connect` (USB clock-sync convergence). Do not command moves until then. The
enable bits are intended to start in the disabled state.

---

## Step 6: Basic motor tests

```gcode
MMU_HOME
MMU_TEST_MOVE MOVE=10 SPEED=10
MMU_IDLER HOME=1
MMU_IDLER GATE=0
MMU_IDLER GATE=4
```

- [ ] Gear moves in the correct direction (positive = load)
- [ ] Selector homes via StallGuard
- [ ] Idler moves to each gate position

---

## Step 7: Calibration

```gcode
MMU_CALIBRATE_SELECTOR
MMU_CALIBRATE_GEAR
```

Idler offsets are stored in `mmu_vars.cfg` (`mmu_idler_offsets`) as idler positions
in **mm** (rotation_distance 40, 16 microsteps: 1 mm = 9 degrees). The list has
`num_gates + 1` entries; the last is the disengaged position. Without saved values the
CAD defaults are used: `[19.7, 15.3, 10.9, 6.4, 2.0, 23.5]`.

```gcode
MMU_CALIBRATE_IDLER                       ; report current calibration
MMU_CALIBRATE_IDLER LGATE=0 POSITION=19.7 ; save idler position for local gate 0 (SAVE=1 is the default)
MMU_CALIBRATE_IDLER LGATE=5 POSITION=23.5 ; LGATE=num_gates = disengaged position
MMU_CALIBRATE_IDLER RESET=1               ; reset to the CAD defaults
```

`GATE=` (global index) can be used instead of `LGATE=`. Automatic idler
calibration is not implemented.

---

## Known Issues / Limitations

1. **Shutdown safety:** on MCU shutdown / emergency stop the shift register outputs
   hold their last latched value - motors are **not** de-energized by the SR.
2. **Boot delay:** first SR write ~30 s after connect (see Step 5).
3. **Idler calibration** is manual.
4. The old `buzz_motor` crash is fixed; the old `mmu_idler.py` / `mmu_selector.py`
   modules no longer exist in this layout (`mmu_machine.py` is still active).
