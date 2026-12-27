# Shomer v2 ROM: TCL Flip 2 T408DL (stock KEKA)

Built by `.github/workflows/build-rom.yml` (run https://github.com/Shomer-TCL/shomer-v2-rom/actions/runs/52151790631, 2026-12-27T18:25Z), from the stock super in release `stock-keka` (SHA-256 `b754b61abcd1c01bbc6fb058ca5c053c3d1dd93306cff07fc8c3d7ab6919739e`).

## Files

- `super.gz.part-000` ... `super.gz.part-006`: the new `super` (gzip), split under 100 MB. Join: `cat super.gz.part-* > super.gz`.
- `super.gz`: 641997930 bytes, SHA-256 `6c7e8b3424e4e3030f8a3b54cfa42822012421fa5cdefda792373d1135ebf660`. Raw `super` (2147483648 bytes) SHA-256 `c96d8c2d703b01013c9510ad375063d4d4a43eab2a6a281de6ee03909b60c0e9`.
- `system`: 930193408 bytes of data used in a 1286766592-byte ext4 filesystem; the 356573184 free bytes were zeroed (zerofree) so they compress away.
- `vendor`: 203833344 bytes of data used in a 204410880-byte ext4 filesystem; the 577536 free bytes were zeroed (zerofree) so they compress away.
- `product`: 74911744 bytes of data used in a 79802368-byte ext4 filesystem; the 4890624 free bytes were zeroed (zerofree) so they compress away.
- `vbmeta.img`: empty vbmeta with verification turned off (avbtool `--flags 2`). The system, vendor and product images were changed, so the stock verity data no longer matches them.
- `SHA256SUMS`: checksums of the parts and vbmeta.img (`sha256sum -c SHA256SUMS`).
- This build's release has two files: `super.raw.gz` (the same bytes as `super.gz`: one gzip of the raw `super`) and `SHA256SUMS` (SHA-256 of `super.raw.gz` and of the raw `super.img`). `vbmeta.img` is here on main.

## Flashing

Needs an unlocked bootloader. The signing keys changed, so user data must be wiped (factory reset).

```
cat super.gz.part-* | gunzip > super.img
fastboot flash vbmeta vbmeta.img
fastboot flash super super.img
fastboot -w
fastboot reboot
```

Not yet tested on a phone.

## What changed

- Partition layout is unchanged: system, vendor and product were edited in place (ext4, loop mount) and written back at their stock offsets. Every stock file keeps its owner, mode and SELinux label; new files are root:root, 0644 (dirs 0755), `u:object_r:system_file:s0`.
- Removed (37):
  - `/product/app/QuickSearchBox/QuickSearchBox.apk`
  - `/product/overlay/ChromeCustomizations-overlay.apk`
  - `/product/overlay/Launcher3-overlay.apk`
  - `/product/overlay/PartnerBookmarksProvider-overlay.apk`
  - `/product/priv-app/SettingsIntelligence/SettingsIntelligence.apk`
  - `/system/apex/com.android.wifi/app/OsuLogin/OsuLogin.apk`
  - `/system/app/AutoDialer/AutoDialer.apk`
  - `/system/app/ChromeCustomizations/ChromeCustomizations.apk`
  - `/system/app/Chromium/Chromium.apk`
  - `/system/app/FunctionSys/FunctionSys.apk`
  - `/system/app/HTMLViewer/HTMLViewer.apk`
  - `/system/app/LocationEM2/LocationEM2.apk`
  - `/system/app/MMITest/MMITest.apk`
  - `/system/app/OP07Browser/OP07Browser.apk`
  - `/system/app/OP07Contacts/OP07Contacts.apk`
  - `/system/app/OP07Dialer/OP07Dialer.apk`
  - `/system/app/OP08Contacts/OP08Contacts.apk`
  - `/system/app/OP08Dialer/OP08Dialer.apk`
  - `/system/app/OP12Contacts/OP12Contacts.apk`
  - `/system/app/OP12Dialer/OP12Dialer.apk`
  - `/system/app/OneTimeInitializerGo/OneTimeInitializerGo.apk`
  - `/system/app/PartnerBookmarksProvider/PartnerBookmarksProvider.apk`
  - `/system/app/PlatformCaptivePortalLogin/PlatformCaptivePortalLogin.apk`
  - `/system/app/TraceurGo/TraceurGo.apk`
  - `/system/priv-app/CarrierLoginEngine/CarrierLoginEngine.apk`
  - `/system/priv-app/DownloadProviderUi/DownloadProviderUi.apk`
  - `/system/priv-app/DynamicSystemInstallationService/DynamicSystemInstallationService.apk`
  - `/system/priv-app/FPEmail/FPEmail.apk`
  - `/system/priv-app/FPEmergencyInfo/FPEmergencyInfo.apk`
  - `/system/priv-app/GDPR/GDPR.apk`
  - `/system/priv-app/JrdFota/JrdFota.apk`
  - `/system/priv-app/Readout/Readout.apk`
  - `/system/system_ext/app/MtkGallery2/galleryfeature/Gallery2Drm/Gallery2Drm.apk`
  - `/system/system_ext/app/MtkGallery2/galleryfeature/Gallery2Gif/Gallery2Gif.apk`
  - `/system/system_ext/app/MtkGallery2/galleryfeature/Gallery2Pq/Gallery2Pq.apk`
  - `/system/system_ext/app/MtkGallery2/galleryfeature/Gallery2PqTool/Gallery2PqTool.apk`
  - `/system/system_ext/app/MtkGallery2/galleryfeature/Gallery2Root/Gallery2Root.apk`
- Replaced (15), same path, old `oat/` removed:
  - `/system/app/Calculator/Calculator.apk` -> `com.shomer.calculator` (Shomer-TCL/DumberKit-Calculator v0.1.3)
  - `/system/app/FPCalendar/FPCalendar.apk` -> `com.shomer.calendar` (Shomer-TCL/Yiddish-Calendar-for-TCL v0.1.5)
  - `/system/app/FPDeskClock/FPDeskClock.apk` -> `com.shomer.clock` (Shomer-TCL/DumberKit-Clock v0.1.2)
  - `/system/app/FileManager/FileManager.apk` -> `com.shomer.files` (Shomer-TCL/MaterialFiles v0.1.3)
  - `/system/app/JrdGallery/JrdGallery.apk` -> `com.shomer.gallery` (Shomer-TCL/G9 v0.1.4)
  - `/system/app/KikaIME_TF/KikaIME_TF.apk` -> `com.shomer.keyboard` (Shomer-TCL/TT9-dictate v0.1.5)
  - `/system/app/Note/Note.apk` -> `com.shomer.notes` (Shomer-TCL/notes v0.1.2)
  - `/system/priv-app/FPContacts/FPContacts.apk` -> `com.shomer.contacts` (Shomer-TCL/DumberKit-Contacts v0.1.7)
  - `/system/priv-app/FPMessaging/FPMessaging.apk` -> `com.shomer.messages` (Shomer-TCL/flip-messages v0.1.7)
  - `/system/priv-app/GcsDialer/GcsDialer.apk` -> `com.shomer.phone` (Shomer-TCL/DumberKit-Phone v0.1.9)
  - `/system/priv-app/JoySystemUI/JoySystemUI.apk` -> `com.android.systemui` (Shomer-TCL/joy-system-ui v0.1.2)
  - `/system/priv-app/Launcher3/Launcher3.apk` -> `com.shomer.launcher` (Shomer-TCL/shomer-launcher v0.1.9)
  - `/system/priv-app/TclMusic/TclMusic.apk` -> `com.shomer.music` (Shomer-TCL/D-PAD-Player android-v0.1.2)
  - `/system/priv-app/TctCamera/TctCamera.apk` -> `com.shomer.camera` (Shomer-TCL/aperture-blackberry v0.1.2)
  - `/system/priv-app/TctSoundRecorder/TctSoundRecorder.apk` -> `com.shomer.recorder` (Shomer-TCL/AudioRecorder v0.1.2)
- Added:
  - `/system/priv-app/ShomerAARE/ShomerAARE.apk` (`com.shomer.aare`, Shomer-TCL/AARE v0.1.2)
  - `/system/priv-app/ShomerSetup/ShomerSetup.apk` (`com.shomer.romsetup`, (built here: setup-app/) -)
  - `/system/priv-app/ShomerSettings/ShomerSettings.apk` (`com.shomer.settings`, Shomer-TCL/shomer-settings v0.1.10)
  - `/system/priv-app/ShomerStore/ShomerStore.apk` (`com.shomer.store`, Shomer-TCL/shomer-store v0.1.7)
  - `/product/overlay/ShomerDefaults-overlay.apk` (framework defaults overlay, overlay/)
  - native libraries of `com.shomer.calculator` in `/system/app/Calculator/lib/arm/` (1 files)
  - native libraries of `com.shomer.camera` in `/system/priv-app/TctCamera/lib/arm/` (3 files)
  - native libraries of `com.shomer.clock` in `/system/app/FPDeskClock/lib/arm/` (1 files)
  - native libraries of `com.shomer.contacts` in `/system/priv-app/FPContacts/lib/arm/` (1 files)
  - native libraries of `com.shomer.files` in `/system/app/FileManager/lib/arm/` (4 files)
  - native libraries of `com.shomer.keyboard` in `/system/app/KikaIME_TF/lib/arm/` (2 files)
  - native libraries of `com.shomer.phone` in `/system/priv-app/GcsDialer/lib/arm/` (1 files)
  - native libraries of `com.shomer.recorder` in `/system/priv-app/TctSoundRecorder/lib/arm/` (1 files)
- Boot animation `/product/media/bootanimation.zip` replaced with the approved one (release `bootanim`, 1184059 bytes, SHA-256 `255a83ef10247dd3ddf8e3cff618d1cff02416b4d3759b29ebe20ee9980bce51`, desc.txt `240 320 20`).
- Power-off animation `/product/media/shutdownanimation.zip` (Tracfone's in stock) replaced with the Shomer one (`media/shutdownanimation.zip`, 632461 bytes, SHA-256 `40b9a304f121631bea464973f6b905b8376c3e4b82940280b6f6beb180734231`, desc.txt `240 320 20`, 2.75 s, no sound).
- `/system/etc/security/otacerts.zip` now holds the production certificate instead of TCL's.
- Keypad layout `/system/usr/keylayout/matrix-keypad.kl`: key 30 MESSENGER -> ENVELOPE; key 138 FAVORITE_CONTACTS -> F11; every other line is as in stock.
- `/vendor/build.prop`: `sys.system_server.install.enable` 1 -> 0, so apps can be installed and updated after boot (TCL's stock install lock is off; the framework overlay also sets `def_allow_install_app` true and ShomerSetup sets the system setting `install_enable` to 0). Every other line is as in stock.

## Signing

- Every APK (120, including framework-res.apk, mediatek-res and the flattened APEX apps) was zipaligned and signed v1+v2+v3 with the Shomer production key (cert SHA-256 `10e9ff9c5eab7e2a12b56eb0a92a012848c3e1953c7ae1a9941cdde2809e3eda`).
- Not re-signed (they must keep Verizon's signature): `/system/app/VZWAPNLib/VZWAPNLib.apk`, `/system/priv-app/VZWAPNService/VZWAPNService.apk`.
- `plat_mac_permissions.xml`: one production signer; packages that were platform- or media-signed in stock keep seinfo `platform` / `media` (81 packages). `vendor_mac_permissions.xml` is empty (the signer would otherwise be listed twice).
- Checked before commit: `apksigner verify` on all 122 APKs, signer is the production key on all but the 2 Verizon APKs, no stock TCL certificate left in any XML or otacerts, `e2fsck -fn` clean on all three images.

## Permissions: what each app was given, and how

No prompts: everything below is granted by the system at first boot.

- **Privileged permissions**: `privapp-permissions-shomer.xml` in each partition's `etc/permissions` (the phone enforces this list: `ro.control_privapp_permissions=enforce`).
- **Runtime (dangerous) permissions**: `/system/etc/default-permissions/default-permissions-shomer.xml`, `fixed="true"` (granted, user is never asked) and `whitelisted="true"` (restricted ones like SMS and call log).
- **Signature permissions**: all Shomer apps are signed with the production key, which is now the platform key, so they hold every signature permission they ask for.
- **Special access** (app ops like display over other apps, all-files access, modify system settings, usage access, install unknown apps): set to allowed by ShomerSetup (`com.shomer.romsetup`, a small privileged app in `/system/priv-app/ShomerSetup`) at every boot for each app that asks, again after an app update. A choice the user makes later is kept.
- **Battery optimization off** (`/system/etc/sysconfig/shomer.xml`): com.shomer.aare, com.shomer.store, com.shomer.messages, com.shomer.phone, com.shomer.romsetup.

### `com.android.systemui`

- Runtime, fixed: ACCESS_COARSE_LOCATION, CAMERA, GET_ACCOUNTS, READ_CONTACTS, READ_EXTERNAL_STORAGE, RECORD_AUDIO
- Special access (app ops, ShomerSetup): MANAGE_EXTERNAL_STORAGE, PACKAGE_USAGE_STATS, SYSTEM_ALERT_WINDOW, WRITE_SETTINGS
- SELinux seinfo: platform

### `com.shomer.aare`

- Privileged (/system/etc/permissions/privapp-permissions-shomer.xml): BLUETOOTH_PRIVILEGED, CAPTURE_AUDIO_OUTPUT, FORCE_STOP_PACKAGES, MODIFY_AUDIO_ROUTING, MODIFY_DAY_NIGHT_MODE, UPDATE_APP_OPS_STATS
- Runtime, fixed: ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION, ANSWER_PHONE_CALLS, READ_CALL_LOG, READ_CONTACTS, READ_PHONE_STATE
- Special access (app ops, ShomerSetup): SYSTEM_ALERT_WINDOW
- Global setting force_resizable_activities=1 (written during the first start by the init service shomer_early_settings, /system/etc/shomer-early-settings.sh; ShomerSetup also sets it) and feature android.software.activities_on_secondary_displays.

### `com.shomer.calculator`


### `com.shomer.calendar`

- Runtime, fixed: ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION, READ_CALENDAR, WRITE_CALENDAR

### `com.shomer.camera`

- Runtime, fixed: ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION, CAMERA, RECORD_AUDIO

### `com.shomer.clock`

- Special access (app ops, ShomerSetup): SYSTEM_ALERT_WINDOW

### `com.shomer.contacts`

- Runtime, fixed: GET_ACCOUNTS, READ_CONTACTS, WRITE_CONTACTS

### `com.shomer.files`

- Runtime, fixed: WRITE_EXTERNAL_STORAGE
- Special access (app ops, ShomerSetup): MANAGE_EXTERNAL_STORAGE

### `com.shomer.gallery`

- Runtime, fixed: READ_EXTERNAL_STORAGE
- System gallery (config_systemGallery overlay: SYSTEM_GALLERY role); app ops write_media_images and write_media_video allowed by ShomerSetup, so it can edit and delete photos and videos without a prompt.

### `com.shomer.keyboard`

- Runtime, fixed: RECORD_AUDIO, WRITE_EXTERNAL_STORAGE
- Turned on and made the default keyboard by ShomerSetup.

### `com.shomer.launcher`

- Runtime, fixed: CALL_PHONE
- Special access (app ops, ShomerSetup): WRITE_SETTINGS
- Home app (replaces Launcher3); notification access and Do Not Disturb access by default (overlay: config_defaultListenerAccessPackages, config_defaultDndAccessPackages).

### `com.shomer.messages`

- Runtime, fixed: CALL_PHONE, READ_CONTACTS, READ_EXTERNAL_STORAGE, READ_PHONE_STATE, READ_SMS, RECEIVE_MMS, RECEIVE_SMS, RECEIVE_WAP_PUSH, RECORD_AUDIO, SEND_SMS
- Special access (app ops, ShomerSetup): MANAGE_EXTERNAL_STORAGE
- Default SMS app (config_defaultSms overlay).

### `com.shomer.music`

- Runtime, fixed: READ_EXTERNAL_STORAGE

### `com.shomer.notes`

- Runtime, fixed: READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE

### `com.shomer.phone`

- Privileged (/system/etc/permissions/privapp-permissions-shomer.xml): CALL_PRIVILEGED, CAPTURE_AUDIO_OUTPUT, WRITE_SECURE_SETTINGS, READ_VOICEMAIL, WRITE_VOICEMAIL
- Runtime, fixed: ANSWER_PHONE_CALLS, CALL_PHONE, READ_CALL_LOG, READ_CONTACTS, READ_PHONE_STATE, RECORD_AUDIO, WRITE_CALL_LOG, WRITE_CONTACTS, ADD_VOICEMAIL
- Special access (app ops, ShomerSetup): SYSTEM_ALERT_WINDOW
- Device admin (ScreenOffAdminReceiver) turned on by ShomerSetup; default Phone app (config_defaultDialer overlay; its in-call service is named com.android.incallui.InCallServiceImpl, the class stock Telecom binds for the system dialer); call screening app (config_defaultCallScreening overlay, and the CALL_SCREENING role from ShomerSetup); Do Not Disturb access (config_defaultDndAccessPackages overlay).

### `com.shomer.recorder`

- Runtime, fixed: RECORD_AUDIO
- App op project_media allowed by ShomerSetup (no screen-capture prompt).

### `com.shomer.romsetup`

- Privileged (/system/etc/permissions/privapp-permissions-shomer.xml): CHANGE_COMPONENT_ENABLED_STATE, INTERACT_ACROSS_USERS, UPDATE_APP_OPS_STATS, WRITE_SECURE_SETTINGS
- The ROM helper itself (setup-app/): WRITE_SECURE_SETTINGS, app-op, device-admin, role and component-state rights. At every boot it also turns off the launcher entries of com.mediatek.gnss.nonframeworklbs/.MainActivity and com.android.settings/.Settings.

### `com.shomer.settings`

- Privileged (/system/etc/permissions/privapp-permissions-shomer.xml): BLUETOOTH_PRIVILEGED, CHANGE_COMPONENT_ENABLED_STATE, CHANGE_CONFIGURATION, CONTROL_DISPLAY_COLOR_TRANSFORMS, DELETE_PACKAGES, FORCE_STOP_PACKAGES, MASTER_CLEAR, MODIFY_DAY_NIGHT_MODE, MODIFY_PHONE_STATE, OVERRIDE_WIFI_CONFIG, POWER_SAVER, READ_NETWORK_USAGE_HISTORY, READ_PRIVILEGED_PHONE_STATE, SET_TIME, SET_TIME_ZONE, TETHER_PRIVILEGED, WRITE_SECURE_SETTINGS
- Runtime, fixed: ACCESS_FINE_LOCATION, READ_CONTACTS, READ_PHONE_NUMBERS, READ_PHONE_STATE
- Special access (app ops, ShomerSetup): WRITE_SETTINGS
- The Settings app (privileged, /system/priv-app/ShomerSettings). ShomerSetup turns off the stock Settings launcher entry (com.android.settings.Settings); the stock app stays for system dialogs.

### `com.shomer.store`

- Privileged (/system/etc/permissions/privapp-permissions-shomer.xml): CHANGE_COMPONENT_ENABLED_STATE, DELETE_CACHE_FILES, DELETE_PACKAGES, FORCE_STOP_PACKAGES, INSTALL_PACKAGES, PACKAGE_USAGE_STATS
- Runtime, fixed: READ_EXTERNAL_STORAGE
- Special access (app ops, ShomerSetup): PACKAGE_USAGE_STATS, REQUEST_INSTALL_PACKAGES
- Device owner (Store admin com.shomer.store/.core.AdminReceiver), set by ShomerSetup at first boot before setup is finished.

Not granted because Android 11 ignores them (maxSdkVersion below 30): `com.shomer.camera` READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE; `com.shomer.contacts` WRITE_EXTERNAL_STORAGE; `com.shomer.gallery` WRITE_EXTERNAL_STORAGE; `com.shomer.messages` WRITE_EXTERNAL_STORAGE; `com.shomer.recorder` READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE.

Stock apps that were kept keep their stock grants. Apps installed later from the Store get their special access from ShomerSetup when they are installed.
