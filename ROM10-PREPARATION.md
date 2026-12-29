# ROM 10 preparation (not released)

ROM build 9 stays on main. This is a separate review/preparation branch.
The application manifest keeps the same 18 package/install paths and uses each
latest stable source release with a byte-identical Store counterpart. Source and
Store version/hash/size are compared as a mandatory preflight and again just
before publication; refresh the manifest if any app has received another update.

## Brightness fix

The exact released SystemUI 0.1.5 and Settings 0.1.13 APKs are paired with the
private source-release asset services-cover-ready.jar. This is a verified
source-level KEKA framework patch, not a Store APK or a standalone ROM.
The live firmware pins lock its exact size, SHA-256, source commit, stock
services.jar hash and two original ODEX/VDEX blob IDs. The offline image editor
requires the precise stock inputs, rejects modified or ambiguous firmware,
checks that only services.jar classes.dex differs, replaces it in place,
preserves ownership/mode/SELinux label, removes just its two obsolete preopt
files and verifies both compatible app markers. The finished image check repeats
the installed firmware/metadata/marker verification.

Settings native Android 11 preference/diagnostic-removal QA passed. SystemUI
and the complete stock framework DEX were assembled and canonical class and ZIP
payload changes verified, with model tests of cover routing. Physical
system_server boot, actual brightness and lid/open/close behavior still need
a spare Flip 2. No physical test or ROM build/release was performed by preparing
this branch.

## Future manual build/release

The manual workflow defaults to publish=false. That builds, checks and retains
a candidate artifact only, without changing main or creating a release. The
release operation requires the explicit publish=true input plus the expected
next build number (10 for this preparation). Both paths verify exact app and
firmware pins; publication checks the latest app releases again and uses a
force-with-lease guard against overwriting newer main. Release only after the
owner authorizes it. Physical acceptance on a spare matching device before
reliance remains required.

Do not add unreviewed apps, alter the stock source branch, or change any
permissions or power behavior unrelated to this repair.
