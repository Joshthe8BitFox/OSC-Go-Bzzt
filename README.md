# OSC-Go-Bzzt

Version 2.0 is a Windows desktop bridge from VRChat OSC to a locally connected PiShock Hub.

Automatic Hub detection only opens known CH340/PiShock-style COM devices. Other COM ports are never probed, preventing interference with headsets and unrelated USB hardware.

At startup, the app advertises a driver-free OSCQuery receiver on its own dynamic port. It does not touch VRChat's port 9001. When VRChat discovers it and sends the first avatar OSC message, automatic Hub monitoring begins. **Scan now** is an explicit manual override.

A full desktop VRChat OSC → PiShock Hub controller. It automatically detects USB hubs, discovers shockers, shows every incoming OSC value live, and maps arbitrary OSC addresses (touch zones, sockets, contacts, avatar parameters) to individual shockers.

## Safety

- The app starts **disarmed**. No mapped action is sent until you click **ARM OUTPUT**.
- **EMERGENCY STOP** instantly latches output off, cancels queued/repeating actions, and sends a zero-intensity stop to every known shocker.
- Intensity and duration are clamped globally and per mapping.
- Validate new mappings with `beep` or low-intensity vibration before enabling stimulation.

## Install and run

### Standalone release

Download `OSC-Go-Bzzt-v2.0.0.exe` from the GitHub v2.0 release and run it. No separate Python installation is required.

### Run from source

Double-click `run.bat`. On its first run, `setup_venv.bat` creates a controlled `.venv`; every later launch uses only `.venv\Scripts\python.exe`. Setup installs the Python-only `zeroconf` package from PyPI, then validates that the selected base Python is 3.11+ and includes a working Tcl/Tk desktop runtime.

For development, an editable install is still available with `python -m pip install -e ".[dev]"`.

VRChat normally sends avatar OSC to UDP port `9001`. OSC-Go-Bzzt **never binds that port**. It uses VRChat's supported OSCQuery discovery to request a separate copy on a dynamically assigned local port, allowing OSCGoesBrrr and other applications to coexist. This needs only the `zeroconf` Python package—no Npcap, packet-capture driver, or Administrator rights.

## Mapping behavior

- Mappings have individual enable/disable checkboxes in the mapping list.
- `Binary`: turns output on for a true/nonzero value and explicitly stops when it becomes false/zero.
- `Proximity`: maps a float across the configured range, updates at 20 Hz by default, and rounds output to the nearest 5%.
- `Pulse`: fires once on a false-to-true transition with configurable duration and timeout.
- Target can be one shocker or `All shockers`.
- Cooldown prevents noisy parameters from generating excessive commands.

Configuration is saved to `%APPDATA%\OSC-Go-Bzzt\config.json` on Windows. Existing PiShock Studio configuration is imported automatically. Logs contain no credentials because the local hub protocol does not need PiShock account credentials.

## Design

The GUI thread never scans ports, reads packets, sleeps, or writes serial data. OSC and scanning use dedicated threads; serial writes use a bounded executor; UI messages use a bounded/coalesced queue. Closing the window and E-stop signal cancellation before closing hardware handles.
