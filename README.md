# Flight Wall SWA

Home Assistant reads a shared Southwest iCloud duty calendar and tracks current flights on a factory FlightWall Mini using the paired app’s cloud API. An offline preview is also available.

## Install through Home Assistant Marketplace

**Marketplace requires a public GitHub repository.** While this repository is private, use the [manual ZIP installation](#manual-zip-installation) below. Connecting GitHub does not remove this requirement.

1. Sign in to Home Assistant as an administrator and open **Settings → Marketplace**. Review the community content warning if prompted.
2. Select **Add from link** in the upper right. Connect GitHub if prompted.
3. Paste `https://github.com/dandol328/TheFlightWallSWA` into **GitHub link** and select **Add**. If asked for a type, choose **Integration** and select **Add** again.
4. Open **Flight Wall SWA**, select **Install**, review the version and confirm **Install**.
5. Restart Home Assistant if prompted. If setup does not open automatically, go to **Settings → Devices & services → Add integration** and search for **Flight Wall SWA**.
6. Continue with [Factory Mini quick start](#factory-mini-quick-start) or [try the offline preview](#offline-preview).

See the [Home Assistant Marketplace guide](https://www.home-assistant.io/integrations/marketplace/#custom-repositories) for GitHub connection and update instructions.

## Manual ZIP installation

1. Sign in to GitHub with access to this repository. On the **main** branch, select **Code → Download ZIP** and extract the archive.
2. Copy the entire `custom_components/flightwall_swa` folder into Home Assistant’s `/config/custom_components/` directory. Verify that `/config/custom_components/flightwall_swa/manifest.json` exists.
3. Restart Home Assistant and open **Settings → Devices & services → Add integration → Flight Wall SWA**.

## Factory Mini quick start

1. Choose **Use factory FlightWall cloud** in setup or Reconfigure. Pause broadcasting before using Reconfigure. No firmware changes are needed.
2. Enter your public iCloud duty calendar link or keep the saved one. With no calendar, the schedule sensor previews sample data but the cloud client only sends manual flights.
3. Enter the paired app’s `x-api-key` and `x-user-id` from a successful `GET /v3/configuration` request. Keep these private. HA stores credentials in its config entry. Protect backups and never commit exports. Setup checks access with a read. Blank credentials reuse saved values during reconfiguration.
4. Open **Flight Wall** in the Home Assistant sidebar. After upgrading, restart HA and reload the browser. Turn **Broadcast** on to sync both calendar and manual flights.

### Sidebar settings

Open **Flight Wall → Settings** as a Home Assistant administrator. On phones, scroll down from the settings form to manage manual flights.

- Paste a replacement public iCloud link or select **Disconnect calendar and keep manual flights**. You can do this while broadcasting. A new link must pass validation before it replaces the saved calendar.
- To connect a Mini from preview mode, enter both the API key and user ID. The integration reloads after the first connection. To change paired credentials later, turn broadcast off first, save and turn broadcast on again.
- Choose **Drop flight after landing** to apply 5, 15 or 30 minutes to new and existing HA-managed flights. The default is 30 minutes. This leaves flights added through the phone app unchanged.
- Grey placeholders confirm which fields are saved. The calendar link appears as `webcal://…icloud.com/********`, and the API key and user ID each show `********`. Reconfigure marks each stored field **Saved**. These are fixed hints. Leaving the fields blank preserves the saved values. Restarting HA or replacing the integration files keeps the configuration entry, including credentials, calendar link and drop delay. Keep the entry during upgrades. Deleting and recreating it loses its settings. Preview mode retains saved credentials for later reuse.
- Adjust the minimum request gap and unchanged-list recheck in seconds. Select **Save settings**. Blank credential and link fields preserve their saved values. Stored secrets are never sent back to the form.
- Select **Close settings** to see the schedule again. Manual additions and removals take effect independently of the settings form.

### Show flights in Home Assistant Calendar

This option is **off by default**, including after an upgrade. In **Flight Wall → Settings**, check **Show flights in Home Assistant Calendar** and select **Save settings**. After the integration reloads, open **Calendar** and select **SWA Flights**. The checkbox is also available in setup and Reconfigure.

- Each dated iCloud leg appears as a separate event, such as **SWA2048 · HOU → ABQ**. Home Assistant displays the event in your selected time zone. The description keeps each airport’s local time and zone.
- This read-only calendar mirrors the feed. Edits, cancellations and removals appear after the next successful refresh. Browsing other dates uses the latest download, including flights outside the 20-leg sidebar preview and the Mini’s five tracking slots.
- No FlightWall credentials or broadcasting are required. Demo flights and manual flight numbers without scheduled times are excluded. The calendar becomes unavailable during an iCloud outage and empty if you disconnect the feed.
- Use `calendar.swa_flights` in Home Assistant calendar triggers and `calendar.get_events` (the entity ID can vary). Uncheck the option to remove the calendar. This leaves iCloud and existing Home Assistant calendars untouched.

### Manage flights in the sidebar

- Enter a number like `1792`, `WN1792` or `SWA1792` and select **Add flight**. For other airlines use an operating callsign. Repeat for additional flights without pausing calendar sync.
- **Remove** releases only the manual selection. A flight also requested by the calendar or the phone app stays tracked. Manual selections persist across restarts.
- **Last confirmed flights** shows the most recent cloud list, its sources and slots used. Check **Waiting** for selections without a confirmed slot. **Schedule** shows up to 20 current and future legs with airport-local times. The panel does not confirm aircraft position or physical display.
- When paused, edits stay in HA until you resume. During a calendar outage changes wait for recovery. In preview mode add cloud credentials under **Settings** to enable controls.

### Automations

Use `text.swa_manual_flight` with `+1792` to add or `-1792` to remove. A plain value such as `854,1792` replaces the entire manual list. An empty string clears manual selections.


```yaml
action: text.set_value
target:
  entity_id: text.swa_manual_flight
data:
  value: "+SWA1792"
```

### Cloud behavior

- Schedule updates are polling based. HA checks iCloud and evaluates active legs approximately every minute. HA can start tracking a calendar leg from departure through scheduled arrival plus the selected delay. For confirmed legs that remain on the calendar, FlightWall handles the actual landing timer, including late arrivals. Updates to the manual field trigger an immediate refresh. After an HA-managed flight disappears from the cloud, HA retires that selection on its next successful check. This includes removals in the phone app. If no landing is detected, remove a manual flight from the sidebar or remove a stale calendar leg from its feed. Calendar failures suspend changes until recovery.
- Five unique slots are available. App entries stay first, then manual flights in entry order, then active legs in departure order. Matching callsigns share a slot. HA removes only rows identified as its own. Turn off broadcasting before uninstalling to clean up managed rows. Verify in the app if clearing fails.
- **Minimum seconds between FlightWall requests** spaces calls by 1–30 seconds (default 2). **Unchanged list recheck** controls background reads from 60 to 3600 seconds (default 600). Changes trigger a fresh read and a revision-checked PATCH only when necessary. A 429 pauses retries for at least 60 seconds using numeric Retry-After or a five-minute fallback.
- `synced` confirms cloud configuration only. `capacity` means some requests could not fit. `conflict` retries after a concurrent edit. `rate_limited` waits for cooldown. For `cloud_auth` refresh the paired credentials. Check the app for `cloud_error`, `cloud_schema` or `save_unconfirmed`. The unofficial API may change. The calendar URL and duty text stay out of FlightWall requests.

## Offline preview

1. Leave the connection fields blank and submit. This runs the example with no network requests to a Mini or iCloud. It repeats daily at the printed CST/MST times, so the demo works outside December. Finished legs drop out.
2. Open **Developer tools → States** and find `sensor.swa_schedule`. To see the next five legs on your dashboard, add a **Manual** card and paste [dashboard.yaml](docs/dashboard.yaml). Adjust entity IDs if Home Assistant added suffixes.

### Connect iCloud

Open **Flight Wall → Settings** and enter your public iCloud Calendar link. Use a dedicated duty calendar. Supported links look like `webcal://pXX-caldav.icloud.com/published/2/…` or the HTTPS equivalent. Leave cloud off for preview only. You can return to the demo in Reconfigure.

Anyone with a public calendar URL can read it. Enter the URL only in HA. Protect your HA configuration, backups and history. HA stores the link and cloud credentials in the configuration entry.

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
- Preview mode checks iCloud every ten minutes over HTTPS. It reads up to 5 MiB, expands recurrences, and considers events from seven days back to 60 days ahead. A valid calendar with no matching legs clears the managed schedule. A failed download or invalid calendar leaves the Mini untouched.

## Verification

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests
```
