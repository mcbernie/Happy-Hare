# Prusa MMU3 Support for Happy Hare - Status & Design Doc

**Branch**: `mmu3`

## Overview

Target setup: the Raspberry Pi talks to the MMU3 board directly over USB (Klipper
on the ATmega32U4) and to the Prusa MK3S+ Einsy board over UART (`/dev/serial0`).
The old approach (bridging the MMU3 through the Einsy USART2) is abandoned.

Authoritative configuration comes from the installer
(`installer/boards/custom/Kconfig.prusa_mmu3`, `installer/mmu_types/Kconfig.prusa`,
`config/base/mmu.cfg`, `config/base/mmu_hardware.cfg`). Related docs:
`klipper-on-mmu3-board.md`, `setup-checklist.md`, `shift_register_module.md`.

## Upstream

- moggieuk/Happy-Hare issue #310 tracks MMU3 support.
  Initial stall was the MMU3's combined selector + idler mechanism.
- This branch implements it; not published upstream (status of upstreaming unverified).

## Hardware Architecture

- **MCU**: ATmega32U4, native USB, Caterina bootloader.
- **Drivers**: 3x TMC2130 on the **hardware SPI** bus (`spi_bus: spi`; PB3 MISO,
  PB2 MOSI, PB1 SCK; PB0 SS is set as output by Klipper's AVR SPI code), chip selects gear PC6, selector PD7, idler PB7.
- **SHR16**: 2x 74HC595 bitbanged via PB5 (data) / PB6 (latch) / PC7 (clock).
  Bits 0-5 = DIR/ENABLE for gear, selector, idler (enables active low); 6-15 LEDs.
- **STEP / DIAG**: gear PB4 / PF4, selector PD4 / PF1, idler PD6 / PF0.
- **Gate sensor (FINDA)**: PF6, configured as the shared exit sensor
  (`mmu_shared_exit_switch_pin`), needs `CONFIG_WANT_BUTTONS` (default `y`).
- No physical selector/idler endstops: both home by StallGuard (virtual endstop).

DIR cannot be driven by stock Klipper from the shift register, so each stepper has a
dummy `dir_pin` and the real DIR bit is written via `dir_sr_pin`
(`extras/mmu_stepper.py`, commit 528e5421). **No Klipper host patch is required.**

## Software Structure (current names)

- `extras/shift_register.py` - virtual chip `mmu_sr` (see `shift_register_module.md`).
- `extras/mmu/unit/selectors/mmu_linear_idler_selector.py` - `LinearIdlerSelector`
  and `LinearSelectorIdler`: selector stepper plus idler stepper replacing the servo.
  Idler offsets per gate are stored in `mmu_vars.cfg` (`mmu_idler_offsets`).
- Steppers are `[mmu_stepper unit0_gear|selector|idler]` with `tmc2130_unit0_*` sections.
- Installer defaults: idler `rotation_distance` 40, idler 16 microsteps, selector
  8 microsteps, SGT selector 15 / idler 10, gear load/unload 25 mm/s @ accel 800
  (AVR move-queue budget, see `mmu3-avr-subsystem` skill).

## Mechanics

1. The selector moves linearly to the target gate.
2. The idler is a rotating barrel pressing the filament of the selected gate against
   the gear. The idler is disengaged while the selector moves, then moved to the
   gate position. Idler homing is StallGuard against the silicone stop at position 0.

## Compatibility

Klipper commit `f7e0207c4` (Nov 2025) changed `cartesian_stepper_alloc`. The branch
includes upstream fix `c096ee21`, so newer Klipper works.

## Known Issues / Limitations

- **Shutdown:** shift register outputs hold their last latched value on MCU
  shutdown / emergency stop; the motors are not de-energized by the SR.
- **Boot:** first SR write ~30 s after `klippy:connect`; enable bits are intended
  to start disabled (another fix for the boot state was in progress at time of
  writing - verify on hardware).
- **USB serial collision:** a second atmega32u4 Klipper MCU also shows up as
  `usb-Klipper_atmega32u4_12345-if00`; set a unique `CONFIG_USB_SERIAL_NUMBER`.
- Idler calibration is manual (`MMU_CALIBRATE_IDLER`); no auto-calibration.
- Never use `miso_pin: mmu:PF6` on the shift register - PF6 is the FINDA.

Resolved since earlier revisions of this document: `buzz_motor` crash, stale
`mmu_idler.py` / `mmu_selector.py` files, idler
`rotation_distance` 128 (now 40), software-SPI TMC config (now hardware SPI),
`gate_switch_pin` (now `mmu_shared_exit_switch_pin`).

## References

- Prusa MMU3 firmware SHR16: https://github.com/prusa3d/Prusa-Firmware-MMU/blob/master/src/hal/avr/shr16.cpp
- Issue: https://github.com/moggieuk/Happy-Hare/issues/310
