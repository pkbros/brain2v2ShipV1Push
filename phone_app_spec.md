# Phone App Spec — Brain2 Pendant Time-Sync (for the app agent)

> **Scope note (2026-10-20).** This contract targets `firmware/meetup_rec/`
> (16 kHz mono recorder + BLE time sync), **not** the current pendant build
> `firmware/dual_mic_rec_v4/`, which has no BLE and no uploader — it records
> 48 kHz stereo + TDoA telemetry to the card. The app remains valid for the
> uploader build; do not assume the v4 pendant speaks this protocol.

> Build a dependency-free, super-micro Android app. Nothing else in this repo
> is yours to change; this MD is the entire contract. Firmware side lives in
> `firmware/meetup_rec/` (ESP32-S3, Arduino core 3.x, bundled BLE library).

## 1. Job (one sentence)

Once an hour (plus on demand), connect to the pendant over BLE, write the
phone's wall-clock into it, read its status, disconnect. Nothing more — no
audio transfer (WiFi does that), no cloud, no accounts.

## 2. Platform (locked)

- Android only. `targetSdk 34` (Android 14, user's phone), `minSdk 26`.
- **Zero external dependencies** — Android framework BLE APIs only
  (`android.bluetooth.*`), no Jetpack/WorkManager/Retrofit. UI is one screen
  ( stock Views, no Compose).
- Background strategy without deps: a **foreground service** with a persistent
  notification ("Brain2 time sync") owning the hourly cadence
  (`AlarmManager.setAndAllowWhileIdle`, inexact — fine for time sync).
  Foreground service is the only reliable zero-dep scheduler on Android 14.

## 3. Permissions (manifest + runtime)

```xml
<uses-permission android:name="android.permission.BLUETOOTH_SCAN"
    android:usesPermissionFlags="neverForLocation" />
<uses-permission android:name="android.permission.BLUETOOTH_CONNECT" />
<uses-permission android:name="android.permission.BLUETOOTH_ADVERTISE" tools:ignore="true" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE" />
<uses-permission android:name="android.permission.FOREGROUND_SERVICE_CONNECTED_DEVICE" />
<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
<uses-permission android:name="android.permission.SCHEDULE_EXACT_ALARM" tools:ignore="true" />
```

Request `BLUETOOTH_SCAN` + `BLUETOOTH_CONNECT` (+ `POST_NOTIFICATIONS` on 13+)
at runtime. No location permission needed with `neverForLocation` on API 31+.
(If the pendant is unpaired, scan still finds it — no bonding required, open
characteristics by design.)

## 4. BLE contract (MUST match firmware byte-for-byte)

- Device name advertised: **`Brain2-Pendant`**
- Service UUID: `7d3a0001-8b9c-4d2e-a1f3-5c6d7e8f90a1`
- Time characteristic UUID: `7d3a0002-8b9c-4d2e-a1f3-5c6d7e8f90a2`
  properties: WRITE (with response). Payload: **8 bytes, little-endian,
  uint64 Unix time in MILLISECONDS** (`System.currentTimeMillis()`).
  Firmware prints `# ble time synced <epoch>`, double-blinks blue, and uses
  `wall = epoch + (millis() − millis_at_sync)` for all file timestamps.
- Status characteristic UUID: `7d3a0003-8b9c-4d2e-a1f3-5c6d7e8f90a3`
  properties: READ. Payload, 4 bytes: `[state u8, files u16 LE, has_time u8]`.
  state: 0=idle, 1=rec-auto, 2=rec-forced, 3=paused. has_time: 0/1.
- MTU: default 23 is fine (8-byte writes fit). No bonding, no encryption.

## 5. Flow (every cycle, hourly + on demand)

1. `BluetoothLeScanner` with `ScanFilter` on the service UUID (10 s timeout).
2. First match → `connectGatt(autoConnect=false)` → discover services.
3. Write epoch to the time characteristic (with response; retry once on 133).
4. Read status characteristic → update UI (state, file count, has_time).
5. `disconnect()` + `close()`. Done — radio silence until next hour.
6. Hourly trigger: inexact alarm → foreground service runs steps 1–5, then
   sleeps. TWS analogy from the user: pendant advertises on power-up, phone
   auto-connects when in range; out of range = skip quietly, retry next hour.

## 6. The one screen

Status line (state word + file count + has_time), last-sync wall time,
next-sync countdown, one **Sync now** button. Log view (last ~20 events with
timestamps). That's the whole UI — micro means micro.

## 7. Sanity + edge rules

- Reject epoch writes outside 2025-01-01 … 2035-01-01 (never write garbage time).
- Pendant off / out of range → log "pendant not found", retry next hour, never crash, never block the service.
- Bluetooth off → prompt once, then stay quiet until next cycle.
- Multiple pendants nearby → connect the strongest RSSI advertising our service UUID.
- Kill/restart safety: service restarts hourly schedule from scratch (stateless; no stored state except last-sync display).

## 8. Acceptance tests (all must pass before handoff)

1. Fresh phone + powered pendant: app finds `Brain2-Pendant` ≤ 10 s, writes epoch, firmware prints sync line, app shows has_time=1.
2. Airplane-mode hour: logged skip, no crash, next hour recovers alone.
3. Kill app mid-cycle ×3: hourly schedule resumes, no zombie connections (check `adb shell dumpsys bluetooth_manager`).
4. 24 h bench: ≥20/24 hourly syncs logged; pendant sidecar wall times within ±2 s of phone clock.
5. Zero dependencies audit: `grep -r "import androidx\|import com\.google\|implementation " app/` returns only the Gradle plugin lines.

## 9. Explicitly out of scope

Audio upload (WiFi), firmware, iOS, accounts/cloud/analytics, UI beyond §6,
any permission beyond §3. If tempted to add a feature, open an issue instead.
