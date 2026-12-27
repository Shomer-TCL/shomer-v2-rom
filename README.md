# Shomer v2 ROM (TCL Flip 2 T408DL)

`main` is rebuilt by the **Build ROM** action (`.github/workflows/build-rom.yml`, run by hand only). Each run replaces `main` with one fresh commit that holds the ROM and this source:

- `super.gz.part-*`, `vbmeta.img`, `SHA256SUMS`, `BUILD.md` (what was removed, replaced, added, signed and granted).
- `scripts/` (build steps, app list `apps.json`, stock list `list.json`), `setup-app/` (ShomerSetup: first-boot grants), `overlay/` (framework defaults), `init/` (settings written during the first start), `media/` (power-off animation, made from the boot animation by `scripts/make_shutdownanim.py`).

The build stops at once if any app in `scripts/apps.json` is not its newest release (`scripts/check_pins.py`).

Inputs: release `stock-keka` (stock super.gz), release `bootanim` (bootanimation.zip), the app releases listed in `scripts/apps.json`, and secrets `ROM_KEYSTORE_B64`, `ROM_KEYSTORE_PASS`, `ROM_TOKEN`. The stock firmware stays on branch `stock-t408dl-keka`.

Private repository: it contains TCL, MediaTek and Verizon firmware. Do not make it public.
