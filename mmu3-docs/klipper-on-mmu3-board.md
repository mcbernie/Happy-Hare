# Flashing Klipper onto the Prusa MMU3 Board

The authoritative pin/driver defaults come from the installer
(`installer/boards/custom/Kconfig.prusa_mmu3`, `installer/mmu_types/Kconfig.prusa`,
`config/base/mmu.cfg`, `config/base/mmu_hardware.cfg`). Prefer generating the
config with the installer over hand-writing it.

## MMU3 Board Hardware

- **MCU**: ATmega32U4, 16 MHz crystal
- **Bootloader**: Caterina (Arduino Leonardo/Pro Micro style, avr109 protocol)
- **USB**: native USB on the ATmega32U4 (no USB-to-UART chip)
- **Drivers**: 3x TMC2130 on the hardware SPI bus; DIR/ENABLE/LEDs on a 74HC595 x2 shift register (SHR16)

## Building Klipper for the ATmega32U4

```bash
cd ~/klipper
make menuconfig
```

```
Micro-controller Architecture: Atmega AVR
Processor model: atmega32u4
Communication interface: USB
```

- Klipper's AVR target has **no bootloader-offset option** for the atmega32u4;
  do not look for one. The firmware is flashed over the existing Caterina bootloader.
- `CONFIG_WANT_BUTTONS` is `y` by default and is required for the FINDA sensor
  (registered via `buttons.register_debounce_button`). Only deselecting it (to save
  flash) would break the sensor.
- `CONFIG_WANT_SOFTWARE_SPI` is **not** needed: the shift register is bitbanged via
  `digital_out` and the TMC2130s use hardware SPI. It is only relevant if a
  `miso_pin` is configured on the shift register (not the case).
- **Set a unique USB serial number.** Klipper on AVR has no chip id; the USB serial
  is `CONFIG_USB_SERIAL_NUMBER` (default `"12345"`). If a second atmega32u4 Klipper
  MCU is attached (e.g. a fan controller), both appear as
  `usb-Klipper_atmega32u4_12345-if00`. Under
  "Enable extra low-level configuration options" -> "USB ids" set a unique value
  (e.g. `mmu3`), giving `/dev/serial/by-id/usb-Klipper_atmega32u4_mmu3-if00`.

```bash
make clean
make
```

Output: `out/klipper.elf`, `out/klipper.hex`.

## Flashing

### Via the Caterina bootloader (avr109)

1. Enter the bootloader:
   - while the original Prusa firmware is running: open the serial port at
     1200 baud and close it again (1200-baud touch), or
   - press RESET (the bootloader stays active for a few seconds).
2. The board appears as a new `/dev/ttyACM*` (check `ls /dev/serial/by-id/` or `dmesg`).
3. Flash:

```bash
avrdude -p atmega32u4 -c avr109 -P /dev/ttyACM0 -b 57600 -D -U flash:w:out/klipper.hex:i
```

**Re-flashing a board that already runs Klipper:** stock AVR Klipper has no
bootloader request; `restart_method: command` only resets the MCU (it does not
stay in the bootloader). Press the board's hardware RESET - Caterina stays in the
bootloader for ~8 s after an external reset - and start avrdude within that window.
The 1200-baud touch only works for the first flash while the Prusa firmware runs.
A fork-only `HAVE_BOOTLOADER_REQUEST` patch in Klipper's `src/avr` (MCU firmware)
would enable a software bootloader entry; it is not part of this repo (unverified).
The `dfu-programmer` / "Arduino CDC bootloader (at 256)" instructions that
appeared in earlier versions of this document do not apply to this board.

### ICSP (fallback / bricked bootloader)

If the board exposes a 6-pin ICSP header, flash with a programmer (e.g. usbasp).
Note this overwrites the Caterina bootloader unless the bootloader region is preserved
(unverified on this board).

## Identifying the USB Device

```bash
ls /dev/serial/by-id/
# usb-Klipper_atmega32u4_<your serial>-if00
```

## printer.cfg

The Pi talks to the Einsy and the MMU3 board directly:

```ini
[mcu]
serial: /dev/serial0        # Einsy (unchanged)

[mcu mmu]
serial: /dev/serial/by-id/usb-Klipper_atmega32u4_mmu3-if00
```

Do **not** set `restart_method: arduino` - that is for boards with a DTR-reset
UART bridge. This is a native-USB board; omit `restart_method` and Klipper
auto-selects `command` (the AVR firmware has the reset command).

The installer writes the `[mcu ...]` section from the chosen serial device; the name
is `[[MCU_NAME]]` of the unit.

## Old Approach (Bridge MCU) - abandoned

Bridging through the Einsy USART2 (`bridge_mcu`) required custom firmware on both
boards, had higher latency and was fragile. Do not use it.

## No Klipper host (klippy) patch needed

Earlier versions required patching Klipper's `stepper.py`. This is no longer the
case (this refers to klippy only, not to MCU firmware options above): DIR is written from Python through `dir_sr_pin` (see `extras/mmu_stepper.py`,
commit 528e5421) and each stepper's `dir_pin` is a dummy GPIO. Nothing under
`klipper-patches/` is needed.

## Klipper version compatibility

Klipper commit `f7e0207c4` (Nov 2025) changed `cartesian_stepper_alloc`. This branch
includes the upstream fix `c096ee21`, so newer Klipper works.

## Pin Reference (ATmega32U4, from the installer defaults)

| Signal | Pin |
|--------|-----|
| Gear STEP / CS / DIAG | PB4 / PC6 / PF4 |
| Selector STEP / CS / DIAG | PD4 / PD7 / PF1 |
| Idler STEP / CS / DIAG | PD6 / PB7 / PF0 |
| Dummy DIR pins (real DIR on SR) | gear PD5, selector PF2, idler PF3 |
| SR DATA / LATCH / CLOCK | PB5 / PB6 / PC7 |
| Gate sensor (FINDA) | PF6 |

DIAG pins use `^!` (pull-up, inverted); CS pins have no inversion.

## TMC2130 SPI: hardware SPI

The TMC2130 drivers are on the ATmega32U4 **hardware SPI** bus
(`spi_bus: spi`): PB3 = MISO, PB2 = MOSI, PB1 = SCK, with PB0 (SS) is set as an
output by Klipper's AVR SPI code (no config needed). Individual chip selects are PC6, PD7, PB7.

Do **not** use `spi_software_*_pin`. Earlier docs listed
`spi_software_mosi_pin=PB5`, `miso=PF6`, `sclk=PC7` - this is wrong. PB5/PC7 are the
shift-register data/clock lines, and **PF6 is the FINDA sensor**.

> **Never set `miso_pin: mmu:PF6` on the shift register** (or anywhere as a
> SPI/shift-register MISO) - PF6 is the filament sensor.

The installer generates the TMC sections (named `tmc2130_<unit>_gear`,
`tmc2130_<unit>_selector`, `tmc2130_<unit>_idler`) with
`spi_bus: spi`; the shift register and the TMC SPI bus do not share pins.
Defaults (installer): gear 0.5 A run / 0.01 A hold, selector 0.8 A / 0.3 A,
idler 0.8 A / 0.1 A; sense resistor 0.110.
