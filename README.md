# Flight Wall SWA

Home Assistant reads a shared Southwest iCloud duty calendar and tracks current flights on a factory FlightWall Mini using the paired app’s cloud API. Local FreeBirdWall control and an offline preview remain available.

## Factory Mini quick start

1. Install the integration as described below. Choose **Use factory FlightWall cloud** in setup or Reconfigure. Turn off **SWA broadcast** before changing settings. Leave the LAN address empty. No firmware changes are needed.
2. Enter your public iCloud duty calendar link or keep the saved one. With no calendar, the schedule sensor previews sample data but the cloud client only sends manual flights.
3. Enter the paired app’s `x-api-key` and `x-user-id` from a successful `GET /v3/configuration` request. Keep these private. HA stores credentials in its config entry. Protect backups and never commit exports. Setup checks access with a read. Blank credentials reuse saved values during reconfiguration.
4. Turn on `switch.swa_broadcast`. Add an Entities card with that switch, `sensor.swa_wall_status`, and `text.swa_manual_flight`. Enter `SWA1792`, `WN1792` or `1792` and submit. Clear the field to release that slot. Other airlines should use operating callsigns. HA submits the identifier directly and does not verify that an aircraft is airborne.
5. To set the same field in an automation, use

```yaml
action: text.set_value
target:
  entity_id: text.swa_manual_flight
data:
  value: "SWA1792"
```

### Cloud behavior

- Schedule updates are polling based. HA checks iCloud and evaluates active legs approximately every minute. A leg is active from scheduled departure until scheduled arrival, regardless of delays. Updates to the manual field trigger an immediate refresh. Manual tracking persists across restarts until cleared. Calendar failures suspend changes until recovery.
- Five unique slots are available. App entries stay first, then the manual field, then active legs in departure order. Matching callsigns share a slot. HA removes only rows identified as its own. Turn off broadcasting before uninstalling to clean up managed rows. Verify in the app if clearing fails.
- **Minimum seconds between FlightWall requests** spaces calls by 1–30 seconds (default 2). **Unchanged list recheck** controls background reads from 60 to 3600 seconds (default 600). Changes trigger a fresh read and a revision-checked PATCH only when necessary. A 429 pauses retries for at least 60 seconds using numeric Retry-After or a five-minute fallback.
- `synced` confirms cloud configuration only. `capacity` means some requests could not fit. `conflict` retries after a concurrent edit. `rate_limited` waits for cooldown. For `cloud_auth` refresh the paired credentials. Check the app for `cloud_error`, `cloud_schema` or `save_unconfirmed`. The unofficial API may change. The calendar URL and duty text stay out of FlightWall requests.

## FreeBirdWall display examples

These are simulated active screens produced by the FreeBirdWall 128 × 64 renderer using the example duty. The real device also cycles through flight status and upcoming legs.

| SWA802 | SWA3779 | SWA2048 |
| --- | --- | --- |
| ![MCI 18:05 CST to SAT 20:05 CST](docs/SWA802.png) | ![SAT 20:45 CST to HOU 21:45 CST](docs/SWA3779.png) | ![HOU 22:30 CST to ABQ 23:55 MST](docs/SWA2048.png) |

Departure and arrival are **scheduled local times**. For example, HOU 22:30 CST to ABQ 23:55 MST is 2 hours 25 minutes. The full duty has 5 hours 25 minutes of block time.

## Try it in Home Assistant

1. Download this branch with **Code → Download ZIP** and unzip it. Copy the entire `custom_components/flightwall_swa` folder into your HA configuration directory. Check that the manifest is at `/config/custom_components/flightwall_swa/manifest.json`.
2. Restart Home Assistant. Open **Settings → Devices & services → Add integration → Flight Wall SWA**. Allow time for HA to install the calendar libraries.
3. Leave the connection fields blank and submit. This runs the example with no network requests to a Mini or iCloud. It repeats daily at the printed CST/MST times, so the demo works outside December. Finished legs drop out.
4. Open **Developer tools → States** and find `sensor.swa_schedule`. To see the next five legs on your dashboard, add a **Manual** card and paste [dashboard.yaml](docs/dashboard.yaml). Adjust entity IDs if Home Assistant added suffixes.

### Connect iCloud

Open the integration's **⋮ → Reconfigure** menu and enter your public iCloud Calendar link. Use a dedicated duty calendar. Supported links look like `webcal://pXX-caldav.icloud.com/published/2/…` or the HTTPS equivalent. Leave cloud off and the Mini address blank for preview only. You can return to the demo in Reconfigure.

Anyone with a public calendar URL can read it. Enter the URL only in HA. Protect your HA configuration, backups and history. HA stores the link, any local pairing key and the last schedule it sent. Local mode sends the display schedule and Sync settings to the Mini. The firmware may independently contact live flight data providers.

The event summary and description can contain several legs, like this example.

```text
Mon Dec 21
Report 17:35 CST
802 MCI 18:05 CST   SAT 20:05 CST
3779 SAT 20:45 CST   HOU 21:45 CST
2048 HOU 22:30 CST   ABQ 23:55 MST
Duty 7:50 Block 5:25 Credit 6.20
```

- Each row needs a flight number (optionally prefixed with WN or SWA), two three-letter airport codes, and both 24-hour times with US zone abbreviations. Printed offsets control the calculation. A date heading without a year uses the nearest year to the calendar event. With no heading, the event start date is used. Set HA's home time zone correctly for UTC events.
- List legs in duty order. The parser handles overnight arrivals, rolled departure dates, folded lines and nonbreaking spaces. It ignores credit totals and events marked cancelled. All matching rows are treated as operating SWA legs. Unrecognized formats are skipped. Check the preview after a roster format change.
- Preview and local modes check iCloud every ten minutes over HTTPS. It reads up to 5 MiB, expands recurrences, and considers events from seven days back to 60 days ahead. A valid calendar with no matching legs clears the managed schedule. A failed download or invalid calendar leaves the Mini untouched.

## Choose the display path

**Keep factory firmware.** Follow the factory Mini quick start above.

**Have HA control the Mini locally.** This requires [FreeBirdWall](https://github.com/MrSco/freebirdwall#install-it), independent third-party firmware. Its installer requires an already Wi-Fi-configured Mini, opening the case and connecting a USB data cable. That can affect warranty or damage the device. Review the project's compatibility checks, backup and recovery instructions first. Stop if the installer rejects the board. This integration cannot check the hardware revision or flash a device.

### Pair a compatible FreeBirdWall Mini

1. Confirm that the FreeBirdWall dashboard opens and the wall clock is correct. Reserve a private IPv4 address in your router. Keep the wall and HA on a trusted LAN. The local dashboard uses plain HTTP, including pairing and subsequent requests. Never expose it to the internet.
2. Review the **Sync** tab. Existing trips or messages can block the first broadcast. Save any manual content you want to retain before clearing it yourself. The integration manages all Sync settings, including the message and upcoming view. Avoid concurrent edits.
3. In HA, **Reconfigure** Flight Wall SWA. Leave the calendar blank to keep the current source. Enter just the Mini's address, e.g. `192.168.1.42`. Enter the six digits on the display within two minutes. Pairing alone sends no schedule.
4. Check the source and legs in HA. Turn on **SWA broadcast**. Verify that **SWA wall status** becomes `synced`. Check the dashboard's Sync tab for saved legs. A flight more than two hours away appears in the upcoming rotation rather than the active screen.
5. Turn **SWA broadcast** off before removing, disabling or reconfiguring the integration. This attempts to clear the managed schedule and disable Sync. It does not restore previous Sync display preferences. Disconnecting HA alone leaves saved trips on the wall.

### Automations and troubleshooting

| Entity | Meaning |
| --- | --- |
| `sensor.swa_schedule` | Current or next flight, or `no_flights`. Attributes include `source`, `legs` and the intended `active_message`. |
| `switch.swa_broadcast` | Available when paired. Starts off. Use `switch.turn_on` and `switch.turn_off` in HA automations. |
| `sensor.swa_wall_status` | `preview` means no wall, `paused` means paired but off, and `synced` means the schedule matched or was acknowledged at the last check. |

- **calendar_error** — Verify sharing, size and feed URL. HA retries on the next minute. The last device schedule can be stale.
- **conflict** — The wall has trips or a message that HA cannot safely replace. Review the Sync tab. **incompatible** means the API response shape changed.
- **wall_error**, **unconfirmed** or **pair_again** — Check Wi-Fi, the reserved IP and the dashboard. If necessary, stop broadcasting, review any saved schedule, and use Reconfigure to request a new code.
- **clear_failed** — HA stopped sending changes, but could not confirm clearing the wall. Check Sync on the device.

HA evaluates the schedule once a minute, stores up to 20 legs on the wall and rechecks unchanged schedules every ten minutes. The Mini shows up to five upcoming departures. The active display prioritizes an in-progress flight, then a flight that arrived within 30 minutes, then the next departure within two hours. The wall has one shared message for the clock times. At transitions the times may lag by a polling interval. If HA or the network goes offline, that message may stay on the previous leg. Use your official roster for duty decisions.

## Verification

The original local integration was tested in Home Assistant Core 2026.12.3 with simulated iCloud downloads, a local HTTP server and the [FreeBirdWall source at 0ee96ab](https://github.com/MrSco/freebirdwall/tree/0ee96ab0643649ca4859ac32ee22480857dd7d15/runtime/firmware). Hardware and a live iCloud link still need verification. The C harness exercises the actual schedule parser, storage format and message renderer. No firmware or credentials are bundled.

```sh
# In a Python 3.14.2+ virtual environment
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests

# Optional on Linux with GCC, libcjson-dev and the source checkout above
bash tests/firmware/check.sh /path/to/freebirdwall
```
