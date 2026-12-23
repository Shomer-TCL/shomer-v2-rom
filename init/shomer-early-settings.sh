#!/system/bin/sh
# Shomer ROM: turns on force_resizable_activities during the first boot (started by shomer-early-settings.rc).
# ActivityTaskManagerService.retrieveSettings reads it once per start, at the end of the system server's start, and
# without it leaves apps on secondary displays (AARE) off until the next start. The settings provider has no default
# for it, so it is written here, once: a value that is already there (0 or 1) is left alone.
# The write waits for the "jobscheduler" service: a settings write makes ContentService create its SyncManager, and
# everything that needs (accounts, notification, power, user) has started by then.
PATH=/system/bin
key=force_resizable_activities
n=0
wrote=no
while [ "$n" -lt 4500 ]; do
    n=$((n + 1))
    case "$(cmd settings get global $key 2>/dev/null)" in
        0|1)
            log -t ShomerEarly "$key is set (written now: $wrote, round $n)"
            exit 0 ;;
        null)
            case "$(service check jobscheduler 2>/dev/null)" in
                *": found") cmd settings put global $key 1 >/dev/null 2>&1; wrote=yes ;;
            esac ;;
    esac
    sleep 0.2
done
log -p w -t ShomerEarly "$key not set, gave up"
exit 0
