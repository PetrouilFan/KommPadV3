# KommPad V3 — Roadmap

## Planned

- [ ] Fix system tray on Linux (Wayland compatibility)
- [ ] Add SIGTERM/SIGINT signal handling for graceful shutdown
- [ ] Thread-safe shared state management
- [ ] Full serial protocol overhaul
  - [ ] Increase baud rate from 9600 to 115200
  - [ ] Add command acknowledgments (request/response instead of fire-and-forget)
  - [ ] Remove debug output from Arduino firmware (splitString, loadDisplayNames debug prints)
  - [ ] Fix device detection speed (reduce per-port timeout from 3s)
  - [ ] Fix Arduino main loop blocking (readStringUntil timeout, encoder busy-wait)
  - [ ] Reduce Python serial poll interval (100ms → faster)
  - [ ] Remove unnecessary startup delay
  - [ ] Add command batching or pipelining for settings push
