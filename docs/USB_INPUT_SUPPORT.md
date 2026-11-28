# Game Bub USB ports, controllers, keyboards and mice

Checked against the public documentation, firmware and hardware sources on
2026-10-15. This describes the inspected source versions; an individual
device's installed firmware may differ.

The handheld USB-C port carries both power and data. Its current firmware
acts as a **USB device**, connecting to a computer or the dock. The dock
provides the **USB host** that communicates with external controllers.

## Current input support

| Connection | Supported inputs |
|---|---|
| Handheld USB-C directly | No external USB controller, keyboard or mouse input in the inspected firmware. Device functions include serial/debug, SD-card mass storage and communication with the dock. |
| Dock USB-A | Xbox Series X/S controllers, generic Xbox-compatible XInput controllers and XInput-compatible dongles. |
| Dock Bluetooth | PlayStation 3/4/5; supported Xbox Wireless models 1708 and 1914; Switch Pro; Wii U Pro; Wii Classic; and many 8BitDo Bluetooth controllers. |
| Keyboard through the dock | No implemented keyboard input path in the inspected firmware. |
| Mouse through the dock, USB or Bluetooth | No implemented mouse input path in the inspected firmware. |

The controller list is documented in the
[official dock guide](https://docs.gamebub.net/user-guide/dock/). Compatibility
depends on the controller model, firmware and operating mode; this is not a
claim that every device sold under those brands works.

The dock firmware includes a generic USB HID driver, but its report handler
still has a TODO to parse reports and produce input events. Enumeration or
receipt of HID reports therefore does not establish working generic gamepad
or keyboard/mouse support. The Bluetooth callback forwards gamepad-class data,
with no keyboard or mouse handling in that path.

Sources:

- [Generic USB HID driver](https://github.com/gamebub/dock-firmware/blob/f326da72ef31ad430f5d6c3c84c19fd99429c395/src/usb_host/hid_drivers/generic.cpp)
- [Bluetooth input callback](https://github.com/gamebub/dock-firmware/blob/f326da72ef31ad430f5d6c3c84c19fd99429c395/src/bluetooth/bluetooth.cpp)
- [Handheld USB modes](https://github.com/elipsitz/gamebub/blob/ce607713c7dcd87fe42d5c0de5d4be040e61a47f/firmware/handheld/src/device/drivers/usb/mod.rs)

## Why the handheld and dock differ

The handheld's USB data lines connect to its ESP32-S3 microcontroller. USB
power feeds its charging/power circuitry. The FPGA receives processed inputs
through the platform interfaces rather than directly decoding USB packets.

In the dock, its RP2040-based controller handles USB hosting and Bluetooth
controllers, then forwards input to the handheld. This division is described
in the creator's [architecture write-up](https://eli.lipsitz.net/posts/introducing-gamebub/).
The current dock firmware sends gamepad connection and input messages through
USB vendor requests; see its
[handheld communication code](https://github.com/gamebub/dock-firmware/blob/f326da72ef31ad430f5d6c3c84c19fd99429c395/rust/src/handheld.rs).

## Can a keyboard work directly on the handheld?

In principle, yes: the ESP32-S3 supports USB host operation. Espressif provides
a [USB host stack](https://docs.espressif.com/projects/esp-idf/en/v5.4.2/esp32s3/api-reference/peripherals/usb_host.html).
The handheld firmware currently implements device modes instead, so a host
mode and keyboard HID handling would need to be added, with deliberate
switching between host operation and the existing computer/dock modes.

Power is a separate constraint. In the published **handheld rev 4.1** design:

- The USB-C CC pins have fixed 5.1 kΩ pull-down resistors, identifying a
  power sink.
- The BQ25616 charger's OTG-enable input, U202 pin 6, is connected to ground.
- The USB connector's VBUS feeds the charging circuitry; the design does not
  provide a firmware-enabled keyboard power output through this arrangement.

These connections were checked in the schematic and an exported netlist from
the [published hardware source](https://github.com/gamebub/gamebub-pcb/tree/88f578a1a4c4096a33ab038eae82348cafab1229/handheld_rev4_1).
The [schematic PDF](https://github.com/gamebub/gamebub-pcb/blob/88f578a1a4c4096a33ab038eae82348cafab1229/handheld_rev4_1/schematic.pdf)
is available there as well. This hardware finding is specifically for that
revision; verify other revisions separately.

Consequently, changing firmware alone would not make an ordinary passive
USB-C adapter power a keyboard. Direct keyboard support would need a suitable
externally powered adapter arrangement or hardware changes as well as the
host firmware. A standard powered hub should not be assumed to solve the
upstream connection and power-role requirements automatically.

## Two different keyboard features

### Keyboard keys mapped to game buttons

For arcade controls, firmware can map selected keys to the existing button
states. The framework already has a microcontroller-written button override
register at `0x1008`, combined with physical buttons. A new framework keyboard
interface is not required merely to turn arrow keys and action keys into the
existing gamepad controls.

This is a relatively modest input feature once the host connection, HID
reports, disconnect handling and power arrangement work. It is not currently
implemented.

### A complete keyboard for computer cores

For IIgs, ADAM and similar machines, the existing interface is insufficient.
`InputV0` supplies only A, B, X, Y, directions, L, R, Start and Select. It
does not transport arbitrary key presses, releases or modifiers.

A complete keyboard path would require:

1. HID keyboard handling in the dock or handheld firmware.
2. A defined key-state/event transport through the handheld firmware to the
   FPGA, with modifier and disconnect/reset handling.
3. An optional framework keyboard interface that preserves existing cores.
4. Translation into each computer core's keyboard matrix or protocol.

This is a larger firmware/framework/core integration task. The optional video
rotation added in our arcade framework fork does not itself add keyboard
support.

References:

- [Current InputV0 interface](https://github.com/alanswx/framework/blob/6e5adf7ed3d8776f504d55e6dbb8d6fcc5cfa930/src/main/scala/net/gamebub/framework/interface/InputV0.scala)
- [Framework register map and button override](https://github.com/alanswx/framework/blob/6e5adf7ed3d8776f504d55e6dbb8d6fcc5cfa930/src/main/scala/platform/handheld/HandheldTop.scala)
- [Handheld gamepad request handling](https://github.com/elipsitz/gamebub/blob/ce607713c7dcd87fe42d5c0de5d4be040e61a47f/firmware/handheld/src/control/mod.rs)

## Mouse support

**Mice are not currently supported**, either directly through the handheld's
USB-C port or through the dock's USB/Bluetooth input paths at the inspected
revisions. This conclusion comes from the firmware paths described above:
the handheld has no USB host input mode, the dock's generic HID report parser
is unfinished, and its Bluetooth callback only forwards gamepad-class data.
Bluepad32's capabilities alone do not establish support in Game Bub's
integration. This was a source inspection, not a physical mouse test.

The framework's `InputV0` also has no mouse motion, wheel or mouse-button
interface. Controller analog axes in the dock protocol do not provide a
defined mouse transport to computer cores.

Adding actual mouse support would require HID report handling, a firmware
transport for relative X/Y motion, buttons and any wheel input, and an optional
framework interface. Each computer core would then translate that input into
its emulated mouse protocol. Motion accumulation and delivery need to preserve
movement between core reads. Direct handheld USB use has the same host-mode
and peripheral-power constraints as a keyboard.

A wired mouse through the dock would be the easiest hardware starting point,
but still needs the firmware/framework/core integration. Mapping mouse buttons
to existing gamepad buttons would be a narrower feature and would not supply
normal mouse movement to IIgs, ADAM or other computer cores.

## Practical starting point

A wired keyboard through the dock is the easiest first implementation:
the USB host and peripheral power already exist. Start with standard keyboard
reports mapped to game buttons, then extend the transport for complete
computer keyboards if needed. Direct handheld support is feasible, but needs
the USB host/device mode transition and power arrangement resolved first.

These are implementation assessments based on the inspected design, not
completed features or results from a physical keyboard test. No firmware,
framework or hardware changes were made as part of this investigation.

## Inspected revisions

| Component | Revision |
|---|---|
| Handheld firmware, upstream default branch `handheld` | `ce607713c7dcd87fe42d5c0de5d4be040e61a47f` |
| Dock firmware, upstream `main` | `f326da72ef31ad430f5d6c3c84c19fd99429c395` |
| Published PCB sources, upstream `main` | `88f578a1a4c4096a33ab038eae82348cafab1229` |
| Our framework rotation fork | `c5dc0d5c441d2d88a1f8ebc372eb71cd8eb92340` (beta5; `InputV0` is now `InputBasicV0`) |

The first three were checked against their live upstream default-branch HEADs
during the investigation. Controller support can change in later firmware.
