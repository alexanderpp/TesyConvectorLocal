# TESY Convector Local for Home Assistant

Control a TESY Wi-Fi convector over your local network. The integration creates a climate entity with power, preset and target-temperature controls. Tested with the TESY CN06AS family and Home Assistant 2026.11.

## Installation

1. In HACS, add this repository as a [custom integration repository](https://hacs.xyz/docs/faq/custom_repositories/) and install **Tesy Convector Local Integration**. For a manual installation, copy `custom_components/tesy_convector_local` into Home Assistant's `custom_components` directory.
2. Restart Home Assistant. Under **Settings → Devices & services**, select **Add integration → Tesy Convector Integration**.
3. Enter the convector's local IPv4 address. Optionally select a room temperature sensor. Setup checks the heater's `POST /getStatus` response. Older heaters that use `GET /status` have a different API.
4. For an existing installation, keep the current entry. If it is disabled, open its menu and select **Enable**. Use **Reconfigure** to update the address or change the room sensor.

## Thermostat behavior

- **Heat** means the heater is switched on. The local status response does not report whether the element is drawing power.
- **Presets** let you select manual heating (shown as **None**), comfort, eco, sleep, or the weekly program. If the heater reports the mode as `off` while powered on, HA shows its power state and offers preset selection.
- **Target temperature** follows the selected mode on the heater. In comfort, eco or sleep mode, adjusting the target updates that preset. Eco and sleep keep their configured duration. In program mode the heater follows its schedule and Home Assistant hides the target control.
- **Current temperature** comes from the optional room sensor. A missing or unavailable sensor leaves the room temperature blank. Power and target controls keep working.
- Home Assistant polls every 30 seconds. A failed poll marks the climate entity unavailable. Polling resumes automatically when the device responds. A DHCP reservation can keep its address stable.
