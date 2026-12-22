# Stock ROM: TCL Flip 2 T408DL, software KEKA

This branch holds the **unmodified stock firmware** of the TCL Flip 2, model **T408DL** (Tracfone / Straight Talk), software version **KEKA**. It is the base for the Shomer v2 ROM. `main` is empty on purpose.

- **Fingerprint:** `TCL/T408DL/Gflip6_TF:11/RP1A.200720.011/KEKA:user/release-keys`
- **Build date:** Thu Dec 28 11:04:06 CST 2023 (`ro.build.date`). Security patch 2021-09-05. Android 11.
- **Hardware:** MediaTek MT6739, 32-bit only (armeabi-v7a). Board `gflip6`, product `Gflip6_TF`. `ro.tct.sys.ver=YKEKUTA0CT00`, `ro.operator.name=TF`.
- **Every APK, with what it does, what can go and what needs its original signature:** [`APKS.md`](APKS.md)

> **Private repository.** This is TCL's copyrighted firmware (plus MediaTek, Verizon and other third-party code), so the repo must stay private. Do not make it public and do not redistribute it.

## What "KEKA" is

KEKA is not a device codename. It is TCL's **software version code** for the T408DL (the Tracfone Flip 2). Other T408DL versions seen: KEE7, KEEZ, KEFH, KEFS. KEKA is the newest one we found (built Dec 2023). The unlocked/international **4058G** runs a different line (UPCI, UPEJ). No public full 4058G dump was found, so KEKA (T408DL) is used here.

## Source

- Taken from **Shomer-TCL/shomer-images, commit `6d009565bc8ad6cd0bbc07110198ae623c9bdf10`, folder `stock/KEKA/`**. That folder is a byte-exact mirror (2026-10-23) of neutronscott's public dump at **https://scottn.us/downloads/flip2/keka/**. The version was confirmed from the dump's own `swversion` partition and from `build.prop`.
- neutronscott's dump came from his own phone. Its `recovery` is his rooted image (see "Left out"). Everything else was checked as follows.
- `super.gz`: 793,679,949 B, SHA-256 `b754b61abcd1c01bbc6fb058ca5c053c3d1dd93306cff07fc8c3d7ab6919739e`.
- Raw `super`: 2,147,483,648 B, SHA-256 `2c9ecff7f57355e852821a0df2f0b5bb6c3008754eadb8799c50acb072787bde`. Its LP metadata (`meta/super-lpmetadata.json`) holds only `system`, `vendor` and `product`.

| Partition (in super) | Bytes | SHA-256 | Start sector / sectors |
|---|---|---|---|
| `product` | 81170432 | `fe32525aec911d3d6f2f3f1049dd6547498b173634723abe866150656e63cabf` | 2048 / 158536 |
| `vendor` | 207777792 | `597d3dfdf2852494862e90237a931d9db1df90800681ab816dfcbdb341725667` | 161792 / 405816 |
| `system` | 1307480064 | `954ebfa3e369fd63f26245638bdba10ce950232a0abba3e8dd179f1fdc31c676` | 569344 / 2553672 |

## Verified stock (Android Verified Boot)

Checked on 2026-12-21 with our own script, which reads the AVB structures and does the RSA and SHA-256 math in Python:

- `vbmeta`, `vbmeta_system` and `vbmeta_vendor`: the RSA signatures verify (SHA256_RSA2048, rollback index 6). The vbmeta public key SHA-256 is `e7ec2b33c27788ff54841fe0b7ba8ca1ff5afb1d0b99c74adba529d16511ca0e`. Its chain descriptors name the keys that actually sign `vbmeta_system` and `vbmeta_vendor`.
- **dm-verity hashtree roots, recomputed from the extracted partition images, match the signed roots exactly:**
  - `system` `0e80385c524849500869cc917aab7c5ae2210fd1e961224ee33ca5975043c565` (signed in `vbmeta_system`)
  - `product` `e99e8d0154ab19f3339551f4b5988eaa0759d4c64b821d87956961e3f3e58534` (signed in `vbmeta_system`)
  - `vendor` `953ee2338df5efca87a6c4d0ca7851dc1d0d76096daaa0fdf1d41006ea6ddb5f` (signed in `vbmeta_vendor`)
- The `dtbo` hash in `vbmeta` (`76ae3491...`) matches too.

So `system`, `vendor`, `product` and `dtbo` are exactly what TCL signed. They were not modified on the dumped phone. `boot`, `vendor_boot` and the bootloader images were not checked this way.

## Layout

| Path | What |
|---|---|
| `system/` | The **system partition root** (system-as-root): `system/system/...` is what the phone mounts at `/system`. `system_ext` is inside it (`system/system/system_ext`), and the APEX modules are flattened directories in `system/system/apex/`. |
| `vendor/` | The vendor partition (`/vendor`). |
| `product/` | The product partition (`/product`). |
| `images/` | Raw partition images under 100 MB, unchanged, plus `images/SHA256SUMS` (`sha256sum -c` format). |
| `meta/` | `*.fs.tsv`: every file and directory with its real mode, uid, gid, SELinux context and capabilities. `*.symlinks.tsv`: every symlink and its target. `super-lpmetadata.json`: the super partition layout. `lp-extract.json`: sizes and hashes of the extracted partitions. |
| `APKS.md` | Full APK list with verdicts. |

## How it was extracted

1. `super.gz` was streamed from shomer-images (parts joined on the fly, then gunzip). The LP metadata was parsed, and each logical partition was cut out by its extents and hashed.
2. Each ext4 image was copied out with `debugfs -R rdump` (read-only; nothing from the firmware was executed). The image was deleted after each step.
3. In git every file is a plain file with mode 644, and **symlinks are not stored as links**. Every symlink and its target is listed in `meta/*.symlinks.tsv` (system 288, vendor 180, product none). **The real owners, modes, SELinux labels and file capabilities are in `meta/*.fs.tsv`.** Both must be re-applied from those lists when an image is rebuilt. Empty directories are not stored in git, but they are listed in `meta/*.fs.tsv`.
4. Every file count and size in the branch was checked against the images: system 2688, vendor 1116, product 105 files.

## Raw images in `images/`

| Image | Bytes | SHA-256 | Note |
|---|---|---|---|
| `boot` | 25165824 | `8ac6fcb8ae08409d6d0b7270cd8f9df9c9fb1b45b612ce8bba809e46c69c1c70` | Kernel + generic ramdisk. |
| `boot_para` | 1048576 | `30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58` |  |
| `dtbo` | 8388608 | `6f9964624fcebd1936350d0e3f97ce8040e210825718a5f9a1852a2e7bc28437` |  |
| `gz1` | 16777216 | `080acf35a507ac9849cfcba47dc2ad83e01b75663a516279c8b9d243b719643e` |  |
| `lk` | 2097152 | `37dd918b0183f5cc0109341108a71c30a41bb438b465860fc25c792879df0d8a` |  |
| `loader_ext1` | 65536 | `f702e5e653c4a95fb5a442142e1775bfe42a96c75a54dfcfe35e14a299c08f3b` |  |
| `logo` | 8388608 | `94a1c2dc26b51c1dcaaf43e0e1819d2522a62a1b45d37154f4b291a195c38266` |  |
| `mcupmfw` | 1048576 | `56f573752f8e6de0f96801bc62156c3e22620abc84c936f4d4e1e31510c44d47` |  |
| `md1dsp` | 16777216 | `c001a379a4aa26fed750b2ebabeadd4d7ac8f7b1df44d03d06eb2b87ecb8e952` | Modem DSP. Never flash from a dump. |
| `mmcblk0boot0` | 4194304 | `44c549a4a3c874d84d6e28028419d05871e92a6e5d66e149eaa2b2bf33d23dd9` | eMMC boot area 0 (preloader). Reference only, NEVER flash. |
| `oembin` | 8388608 | `bfcd7b99f8c5623c4f20b9358ab69467aebdcdf2dc664d34f4204dfd8ea7b28b` |  |
| `recovery-genuine` | 25165824 | `4fa8dacf08c9fe2131616d377b6c4da5b44bb504df1c67274c37aa7c38b551d3` | Genuine stock KEKA recovery, rebuilt from `boot` + `/vendor/recovery-from-boot.p` (not part of the dump, see below). |
| `spmfw` | 1048576 | `a9e7f1eb2c6943021903ff1a7983abea64022300f39e3c8e1a00cb723d15b0a7` |  |
| `swversion` | 3014656 | `c5c33c0dfc90985a13ead479ef33dadb48f196f6c809c065b5377350ea3f4f46` | Holds the software version string (KEKA). |
| `tee1` | 3145728 | `9806a1e9c6b234e87a90f578f9539496e24cb227dd20005c4c8af88e44494ecc` |  |
| `tee2` | 9961472 | `96121a852067f181aa4e8da3c8daec21a344d26073f2d90a84a35ff0a9494406` |  |
| `vbmeta` | 1048576 | `0f1c398d3a7699701616b19a8d572c99a574d8dfdcd0285ed6e767872d14d0f8` |  |
| `vbmeta_system` | 1048576 | `c482fe430b276d3fa26d7d08a9de8f6080baf276f1953609c9850946c886aa92` |  |
| `vbmeta_vendor` | 1048576 | `b77ed5c44d6046122ac5e9305ba7553499aa2eb27eecc4dfcca9ceb9f02ddb7c` |  |
| `vendor_boot` | 67108864 | `3b6a07d0d404fab4e23b6d34bc6696a6a312dd92821332385e5af7c01c421351` | Vendor ramdisk + DTB. |

## Left out of this branch, and why

| Image | Bytes | SHA-256 | URL | Why |
|---|---|---|---|---|
| `efuse` | 524288 | `285cea2251f472c67f0eb7e218f3ab69184010f5f63a0e2a00048dc0c0d6c73a` | https://scottn.us/downloads/flip2/keka/efuse | Per-device (eFuse dump of the dumped phone). |
| `frp` | 1048576 | `eccfa95f82fcbfbf9c15a9f2f50749a33b6fd5d66604c0768ec8daa1612e7a36` | https://scottn.us/downloads/flip2/keka/frp | Per-device (Factory Reset Protection data of the dumped phone). |
| `metadata` | 33554432 | `83ee47245398adee79bd9c0a8bc57b821e92aba10f5f9ade8a5d1fae4d8c4302` | https://scottn.us/downloads/flip2/keka/metadata | Per-device (encryption metadata of the dumped phone). |
| `mmcblk0rpmb` | 4194304 | `b77b5ac1e87dae8050ac63614c22070ab608ac8732fc182f275501050db92ebf` | https://scottn.us/downloads/flip2/keka/mmcblk0rpmb | Per-device (RPMB, replay-protected keys/counters of the dumped phone). |
| `sec1` | 2097152 | `5647f05ec18958947d32874eeb788fa396a05d0bab7c1b71f112ceb7e9b31eee` | https://scottn.us/downloads/flip2/keka/sec1 | Per-device security data of the dumped phone. |
| `mmcblk0boot1` | 4194304 | `44c549a4a3c874d84d6e28028419d05871e92a6e5d66e149eaa2b2bf33d23dd9` | https://scottn.us/downloads/flip2/keka/mmcblk0boot1 | Byte-identical to `mmcblk0boot0` (same SHA-256). |
| `gz2` | 16777216 | `080acf35a507ac9849cfcba47dc2ad83e01b75663a516279c8b9d243b719643e` | https://scottn.us/downloads/flip2/keka/gz2 | Byte-identical to `gz1`. |
| `lk2` | 2097152 | `37dd918b0183f5cc0109341108a71c30a41bb438b465860fc25c792879df0d8a` | https://scottn.us/downloads/flip2/keka/lk2 | Byte-identical to `lk`. |
| `loader_ext2` | 65536 | `f702e5e653c4a95fb5a442142e1775bfe42a96c75a54dfcfe35e14a299c08f3b` | https://scottn.us/downloads/flip2/keka/loader_ext2 | Byte-identical to `loader_ext1`. |
| `recovery` | 25165824 | `394ad6bb38321565b121dec8c5dff098cd238919b766f9cbc0c994f4f0a376ac` | https://scottn.us/downloads/flip2/keka/recovery | NOT stock: neutronscott's rooted `recovery2.img` (Magisk su + BusyBox, `ro.adb.secure=0`). Use `recovery-genuine`. |
| `super.gz` | 793679949 | `b754b61abcd1c01bbc6fb058ca5c053c3d1dd93306cff07fc8c3d7ab6919739e` | https://scottn.us/downloads/flip2/keka/super.gz | Too big for git (> 100 MB). Its contents are here unpacked as `system/`, `vendor/`, `product/` (and `meta/`). The file itself is in Shomer-TCL/shomer-images commit `6d009565` as 9 parts `stock/KEKA/super.gz.part-000..008`. |

The dump has no `md1img` (modem), no `nvram`/`nvdata`/`nvcfg`/`proinfo`/`persist`/`seccfg`/`userdata`, and no MediaTek scatter file. Those are not here.

## Safety

- **Never flash `mmcblk0boot0` (preloader), `md1dsp` or any modem/nvram/proinfo image from a dump.** A wrong preloader can brick the phone for good. nvram and proinfo carry the IMEI.
- The per-device images listed above were left out because they belong to the phone that was dumped.
- The genuine stock recovery is `images/recovery-genuine`: SHA-256 `4fa8dacf08c9fe2131616d377b6c4da5b44bb504df1c67274c37aa7c38b551d3`, SHA-1 `40e9d0d4bc1e10efa308e9a279f70b2300ff9200`. It was rebuilt the same way the phone rebuilds it on every boot: `applypatch` of `/vendor/recovery-from-boot.p` onto `images/boot`, giving the SHA-1 written in `/vendor/bin/install-recovery.sh`.

## Other firmware that exists

- **T408DL:** KEE7 (also in the shomer-images history, `stock/KEE7/`), KEEZ, KEFH, KEFS, KEKA. KEFS_Main.7z and KEKA_Main.7z are in the public JTech "Roms" Google Drive folder for the T408DL.
- **4058G:** versions UPCI and UPEJ. No public full dump was found. shomer-images `stock/UPCI/` has only the 3 vbmeta images and recovery from the owner's own phone.
