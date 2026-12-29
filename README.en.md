# LINAK BLE Remote Control for Home Assistant

[German documentation](README.md) · [ESPHome firmware](firmware/README.md)

An independent community integration for compatible LINAK BLE2LIN television lifts.
It mirrors a two-button remote: open, close, and (where supported by the controller)
press the same direction again to stop. The original controller determines the
movement and physical limits. No modification of the lift is required for a
compatible installation.

## Features
- Direct button control, optional monitored test modes and diagnostic reads.
- Position reporting and restoration of the last measured stationary position.
- Device triggers for confirmed full open and close trips.
- Compatible ESPHome Bluetooth proxy connectivity, with optional per-peer MTU
  optimisation using custom firmware.
- Configurable connection hold, polling interval and endpoint raw values.

## Quick start
1. Add this repository to HACS as a custom Integration repository and install.
2. Restart Home Assistant and add **LINAK BLE Fernbedienung** in Devices & Services.
3. Choose the visible BLE2LIN receiver and Bluetooth adapter and name the lift.
4. Use the diagnostic button **LINAK Position authentifiziert lesen** to read
   each fully stationary endpoint. Enter the raw values in the options.
5. Choose direct button control for compatible two-button controllers and verify
   behaviour with a clear travel path and an independent local stop option.

The standard ESPHome proxy is supported without firmware changes. The optional
MTU optimisation is documented separately and is not required for setup.

**Existing 1.x installations:** release 2.0 changes the integration domain from
`linak_test` to `linak_ble_remote`. Follow the [migration guide](docs/migration-2.0.md)
before restarting after an update. The firmware repository URL remains unchanged.

## Position readings and connection hold
Direct mode stops post-command position readings after two stationary samples at
the target endpoint, or confirmed rest after observed movement. The connection
remains available until the configured hold expires; new commands resume
readings. A stale opposite endpoint on a settled, held connection is refreshed
once (up to one second) when needed for full-trip recognition. A failed refresh
does not establish a full trip or cause a pulse to be repeated. External operation
after monitoring stops is not detected without a new position read.

A transient read timeout in direct mode is retried up to twice on the same
connected session, after 150 ms each, without extending the hold or repeating any
motor pulse. Button presses take priority over scheduled retries. A recovered
sample can still contribute to a full-trip event only within the existing
3.5-second maximum measurement gap and other full-trip criteria.

After restart, the cover displays the persisted stationary position (if available)
with `position_restored: true`, even when the initial read fails. A new measurement
or a command invalidating the position clears this fallback. The stored position
is not live evidence and never establishes a full trip. For automations requiring
confirmed endpoints, use the position sensor and its `current_confirmed` attribute.

During motion, each valid measured raw position is also published as cover
percentage (1–99%, reserving 0% and 100% for stationary endpoints). No extra
Bluetooth reads are needed; control, full-trip detection and persistent rest
position are unchanged.

When the same direction is pressed again during freshly measured motion on the
held link, the last measured percentage stays visible until the next read, marked
`position_pending: true` with its original timestamp. It is not proof of stopping.
Failed reads/writes or an ended session invalidate the display as before.

## Limitations
Additional models and proxy combinations require real-world validation.
The position may be stale if the device is unreachable or is operated externally.
Full-trip triggers require observed motion and confirmed endpoints; they are not
safety features. Bluetooth is not an emergency stop control.

This is not an official LINAK or Modline product. Brand names and logos belong
to their respective owners.
