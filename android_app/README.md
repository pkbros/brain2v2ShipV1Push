# Brain2 Sync — phone app (minimal, zero dependencies)

Hourly BLE time-sync for the pendant (`firmware/meetup_rec/`). Full contract: `phone_app_spec.md`.

## 0. What this costs your PC (read first)

Everything below is **portable ZIPs, no installers, no admin**: one folder `D:\android\`
holding a JDK, the SDK, and Gradle (~1.5–2 GB total, mostly the Gradle cache).
To uninstall afterwards: delete `D:\android\` + `%USERPROFILE%\.gradle\`,
unset the two env vars. Machine back to normal.

## 1. Toolchain (one time)

In one PowerShell (normal user, no admin):

```powershell
# 1. JDK 17 portable (Eclipse Temurin ZIP) -> D:\android\jdk17
$env:JAVA_HOME = "D:\android\jdk17"; $env:Path = "D:\android\jdk17\bin;$env:Path"
java -version   # want 17.x

# 2. Android cmdline-tools ZIP -> D:\android\sdk\cmdline-tools\latest\
$env:ANDROID_SDK_ROOT = "D:\android\sdk"; $env:Path = "D:\android\sdk\cmdline-tools\latest\bin;$env:Path"
sdkmanager "platforms;android-34" "build-tools;34.0.0" "platform-tools"

# 3. Gradle 8.7 binary ZIP -> D:\android\gradle-8.7
$env:Path = "D:\android\gradle-8.7\bin;$env:Path"
gradle --version   # want 8.7+
```

(Tip: put the three `$env:` lines in a `env.ps1` and dot-source it per session —
nothing system-wide, nothing permanent.)

## 2. Build + install (one command each)

```powershell
# from the repo root
"ANDROID_SDK_ROOT=D:\android\sdk" | Out-File -Encoding ascii phone_app\local.properties
gradle -p phone_app assembleDebug
# APK lands at phone_app\app\build\outputs\apk\debug\app-debug.apk
D:\android\sdk\platform-tools\adb.exe install -r phone_app\app\build\outputs\apk\debug\app-debug.apk
```

`local.properties` is git-ignored (your paths, not the repo's).

## 3. First run

1. Power the pendant (red-blue blink = advertising).
2. Open the app → grant Bluetooth (+ Notifications) → tap **Sync now**.
3. App shows `has_time=1`; pendant serial prints `# ble time synced`.
4. Done — hourly syncs run on their own. Open the app once after every phone reboot (no boot permission by design, spec §9).

## 4. Acceptance checklist (needs phone + pendant, spec §8)

- [ ] Fresh phone + pendant: found ≤ 10 s, epoch written, `has_time=1`.
- [ ] Airplane-mode hour: logged skip, no crash, next hour recovers.
- [ ] Kill app mid-cycle ×3: schedule resumes, `adb shell dumpsys bluetooth_manager` shows no zombies.
- [ ] 24 h bench: ≥20/24 syncs; sidecar wall times within ±2 s of phone clock.
- [ ] Zero-dep audit: `grep -r "import androidx\|import com\.google\|implementation " app/` → only Gradle plugin lines.

## 5. Uninstall (back to normal)

```powershell
Remove-Item -Recurse -Force D:\android, "$env:USERPROFILE\.gradle"
# then drop the $env: lines (or just close the terminal — they were never system-wide)
```

## 6. Troubleshooting (learned on this PC)

- `sdkmanager --licenses` cannot accept interactively here (no console), and
  the SDK packages were placed manually from `dl.google.com` zips (URLs +
  SHA1 in the repo `repository2-1.xml`). If a future package complains about
  licenses, the acceptance files live in `D:\android\sdk\licenses\` and must
  contain these exact hashes, each separated by a blank line:
  `android-sdk-license`: `8933bad…c55`, `d56f5187…481e`, `24333f8a…1fee`;
  `android-sdk-preview-license`: `84831b94…d8abd`.
  (Full strings: F-Droid `provision-android-sdk` — same file layout.)
- Keep both `platforms/android-34` and `platforms/android-34-ext12`
  (same content): the Gradle build reads the first, `sdkmanager` expects the
  second. Deleting either re-breaks something.
