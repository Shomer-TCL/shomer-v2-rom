package com.shomer.romsetup;

import android.app.AppOpsManager;
import android.app.NotificationManager;
import android.app.role.RoleManager;
import android.app.admin.DevicePolicyManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.PermissionInfo;
import android.os.Process;
import android.os.UserHandle;
import android.provider.Settings;
import android.util.Log;

import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

/**
 * Runs at every boot (and when a Shomer app is installed or updated). Each step in run() is done once
 * (remembered in device-protected prefs), so a later choice by the user is not undone.
 * App ops are re-applied when an app's version changes, so updated apps get new grants too.
 * everyBoot() checks its settings at every boot and only changes what is not set yet.
 */
public class BootReceiver extends BroadcastReceiver {
    static final String TAG = "ShomerSetup";
    static final String[] APPS = {
        "com.shomer.aare", "com.shomer.store", "com.shomer.phone", "com.shomer.messages",
        "com.shomer.contacts", "com.shomer.launcher", "com.shomer.keyboard", "com.shomer.clock",
        "com.shomer.calculator", "com.shomer.calendar", "com.shomer.files", "com.shomer.gallery",
        "com.shomer.notes", "com.shomer.music", "com.shomer.camera", "com.shomer.recorder",
        "com.shomer.settings", "com.android.systemui",
    };
    static final String IME = "com.shomer.keyboard/io.github.sspanak.tt9.ime.TraditionalT9";
    static final ComponentName STORE_ADMIN = new ComponentName("com.shomer.store", "com.shomer.store.core.AdminReceiver");
    static final ComponentName PHONE_ADMIN = new ComponentName("com.shomer.phone", "com.shomer.phone.receivers.ScreenOffAdminReceiver");
    static final String PHONE = "com.shomer.phone";
    static final String GALLERY = "com.shomer.gallery";
    static final String RECORDER = "com.shomer.recorder";
    /** {app op, package}: allowed at every boot (the overlay's SYSTEM_GALLERY role covers a fresh phone only). */
    static final String[][] OPS = {
        {"android:write_media_images", GALLERY},
        {"android:write_media_video", GALLERY},
        {"android:project_media", RECORDER},
    };
    /** Launcher entries of stock apps that stay in the image; turned off at every boot. scripts/check_image.py reads this list. */
    static final String[] DISABLE = {
        "com.mediatek.gnss.nonframeworklbs/com.mediatek.gnss.nonframeworklbs.MainActivity",
        "com.android.settings/com.android.settings.Settings",
    };
    /** TCL's Settings.System key: 0 = app installs allowed after boot (the stock *#*#2880#*#* code sets it). */
    static final String INSTALL_ENABLE = "install_enable";
    static final String ROLE_CALL_SCREENING = "android.app.role.CALL_SCREENING";

    @Override
    public void onReceive(Context context, Intent intent) {
        final PendingResult pr = goAsync();
        final Context ctx = context.createDeviceProtectedStorageContext();
        new Thread(new Runnable() {
            @Override public void run() {
                try { BootReceiver.run(ctx); } catch (Throwable t) { Log.e(TAG, "setup failed", t); }
                finally { pr.finish(); }
            }
        }).start();
    }

    static synchronized void run(Context ctx) {
        SharedPreferences sp = ctx.getSharedPreferences("done", Context.MODE_PRIVATE);
        ContentResolver cr = ctx.getContentResolver();
        if (!sp.getBoolean("resizable", false)) {
            try {
                Settings.Global.putInt(cr, "force_resizable_activities", 1);
                sp.edit().putBoolean("resizable", true).apply();
            } catch (Throwable t) { Log.w(TAG, "force_resizable_activities", t); }
        }
        appOps(ctx, sp);
        everyBoot(ctx);
        if (!sp.getBoolean("ime", false) && installed(ctx, "com.shomer.keyboard")) {
            try {
                String en = Settings.Secure.getString(cr, Settings.Secure.ENABLED_INPUT_METHODS);
                if (en == null || en.isEmpty()) en = IME;
                else if (!(":" + en + ":").contains(":" + IME + ":") && !en.startsWith(IME + ";")) en = IME + ":" + en;
                Settings.Secure.putString(cr, Settings.Secure.ENABLED_INPUT_METHODS, en);
                Settings.Secure.putString(cr, Settings.Secure.DEFAULT_INPUT_METHOD, IME);
                sp.edit().putBoolean("ime", true).apply();
            } catch (Throwable t) { Log.w(TAG, "ime", t); }
        }
        DevicePolicyManager dpm = ctx.getSystemService(DevicePolicyManager.class);
        if (!sp.getBoolean("phoneAdmin", false) && installed(ctx, PHONE_ADMIN.getPackageName())) {
            try {
                if (!dpm.isAdminActive(PHONE_ADMIN)) setActiveAdmin(dpm, PHONE_ADMIN);
                sp.edit().putBoolean("phoneAdmin", true).apply();
            } catch (Throwable t) { Log.w(TAG, "phone admin", t); }
        }
        if (!sp.getBoolean("storeOwner", false) && installed(ctx, STORE_ADMIN.getPackageName())) {
            try {
                if (!dpm.isDeviceOwnerApp(STORE_ADMIN.getPackageName())) {
                    if (!dpm.isAdminActive(STORE_ADMIN)) setActiveAdmin(dpm, STORE_ADMIN);
                    try {
                        DevicePolicyManager.class.getMethod("setDeviceOwner", ComponentName.class, String.class, int.class)
                            .invoke(dpm, STORE_ADMIN, "Shomer Store", 0);
                    } catch (NoSuchMethodException e) {
                        DevicePolicyManager.class.getMethod("setDeviceOwner", ComponentName.class, String.class)
                            .invoke(dpm, STORE_ADMIN, "Shomer Store");
                    }
                }
                sp.edit().putBoolean("storeOwner", dpm.isDeviceOwnerApp(STORE_ADMIN.getPackageName())).apply();
                Log.i(TAG, "store device owner: " + dpm.isDeviceOwnerApp(STORE_ADMIN.getPackageName()));
            } catch (Throwable t) { Log.w(TAG, "store device owner", t); }
        }
    }

    /** Idempotent: each item is checked first and only set when it is not already so. */
    static void everyBoot(Context ctx) {
        PackageManager pm = ctx.getPackageManager();
        AppOpsManager aom = ctx.getSystemService(AppOpsManager.class);
        for (String[] o : OPS) {
            try {
                int uid = pm.getApplicationInfo(o[1], 0).uid;
                int mode = -1;
                try { mode = aom.unsafeCheckOpNoThrow(o[0], uid, o[1]); } catch (Throwable t) { /* set it anyway */ }
                if (mode == AppOpsManager.MODE_ALLOWED) continue;
                AppOpsManager.class.getMethod("setMode", String.class, int.class, String.class, int.class)
                    .invoke(aom, o[0], uid, o[1], AppOpsManager.MODE_ALLOWED);
                Log.i(TAG, "allowed " + o[0] + " for " + o[1]);
            } catch (PackageManager.NameNotFoundException e) {
                // app not installed
            } catch (Throwable t) { Log.w(TAG, "appop " + o[0] + " " + o[1], t); }
        }
        // TCL's install lock (stock PackageManagerService): installs after boot are refused unless this system
        // setting is 0 (or def_allow_install_app is true, which the framework overlay sets). Privileged apps may write it.
        try {
            ContentResolver cr = ctx.getContentResolver();
            if (Settings.System.getInt(cr, INSTALL_ENABLE, 1) != 0) {
                Settings.System.putInt(cr, INSTALL_ENABLE, 0);
                Log.i(TAG, INSTALL_ENABLE + " set to 0 (installs allowed)");
            }
        } catch (Throwable t) { Log.w(TAG, INSTALL_ENABLE, t); }
        // Do Not Disturb access for the phone app (ringer toggle). Android 11 lets only the system uid or the
        // shell change it, so this is expected to be refused; config_defaultDndAccessPackages covers a fresh phone.
        if (installed(ctx, PHONE)) {
            try {
                NotificationManager.class.getMethod("setNotificationPolicyAccessGranted", String.class, boolean.class)
                    .invoke(ctx.getSystemService(NotificationManager.class), PHONE, true);
                Log.i(TAG, "DND access granted to " + PHONE);
            } catch (Throwable t) {
                Throwable c = t.getCause() != null ? t.getCause() : t;
                Log.i(TAG, "DND access for " + PHONE + " not set here: " + c);
            }
        }
        // Call screening role (blocked numbers) for the phone app, when no app holds it.
        if (installed(ctx, PHONE)) {
            try { callScreeningRole(ctx); } catch (Throwable t) { Log.w(TAG, "call screening role", t); }
        }
        for (String c : DISABLE) {
            ComponentName cn = ComponentName.unflattenFromString(c);
            if (cn == null || !installed(ctx, cn.getPackageName())) continue;
            try {
                if (pm.getComponentEnabledSetting(cn) == PackageManager.COMPONENT_ENABLED_STATE_DISABLED) continue;
                pm.setComponentEnabledSetting(cn, PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP);
                Log.i(TAG, "disabled " + c);
            } catch (Throwable t) { Log.w(TAG, "disable " + c, t); }
        }
    }

    @SuppressWarnings("unchecked")
    static void callScreeningRole(Context ctx) throws Exception {
        RoleManager rm = ctx.getSystemService(RoleManager.class);
        if (rm == null || !rm.isRoleAvailable(ROLE_CALL_SCREENING)) { Log.i(TAG, "no call screening role"); return; }
        List<String> holders = (List<String>) RoleManager.class.getMethod("getRoleHolders", String.class).invoke(rm, ROLE_CALL_SCREENING);
        if (holders != null && !holders.isEmpty()) return;  // the phone app, or one the user chose
        final CountDownLatch done = new CountDownLatch(1);
        final boolean[] ok = {false};
        Executor direct = new Executor() { @Override public void execute(Runnable r) { r.run(); } };
        Consumer<Boolean> cb = new Consumer<Boolean>() {
            @Override public void accept(Boolean b) { ok[0] = b != null && b; done.countDown(); }
        };
        RoleManager.class.getMethod("addRoleHolderAsUser", String.class, String.class, int.class, UserHandle.class, Executor.class, Consumer.class)
            .invoke(rm, ROLE_CALL_SCREENING, PHONE, 0, Process.myUserHandle(), direct, cb);
        boolean answered = done.await(10, TimeUnit.SECONDS);
        Log.i(TAG, "call screening role for " + PHONE + ": " + (answered ? (ok[0] ? "set" : "refused") : "no answer"));
    }

    static void setActiveAdmin(DevicePolicyManager dpm, ComponentName cn) throws Exception {
        DevicePolicyManager.class.getMethod("setActiveAdmin", ComponentName.class, boolean.class, int.class)
            .invoke(dpm, cn, false, 0);
    }

    static boolean installed(Context ctx, String pkg) {
        try { ctx.getPackageManager().getPackageInfo(pkg, 0); return true; }
        catch (PackageManager.NameNotFoundException e) { return false; }
    }

    /** Allow every app-op permission (display over apps, all-files access, write settings, usage access, ...). */
    static void appOps(Context ctx, SharedPreferences sp) {
        PackageManager pm = ctx.getPackageManager();
        AppOpsManager aom = ctx.getSystemService(AppOpsManager.class);
        for (String pkg : APPS) {
            PackageInfo pi;
            try { pi = pm.getPackageInfo(pkg, PackageManager.GET_PERMISSIONS); }
            catch (PackageManager.NameNotFoundException e) { continue; }
            String key = "ops:" + pkg;
            if (sp.getLong(key, -1) == pi.getLongVersionCode()) continue;
            boolean ok = true;
            if (pi.requestedPermissions != null) for (String perm : pi.requestedPermissions) {
                try {
                    PermissionInfo p = pm.getPermissionInfo(perm, 0);
                    if ((p.getProtectionFlags() & PermissionInfo.PROTECTION_FLAG_APPOP) == 0) continue;
                    String op = AppOpsManager.permissionToOp(perm);
                    if (op == null) continue;
                    AppOpsManager.class.getMethod("setMode", String.class, int.class, String.class, int.class)
                        .invoke(aom, op, pi.applicationInfo.uid, pkg, AppOpsManager.MODE_ALLOWED);
                    Log.i(TAG, "allowed " + op + " for " + pkg);
                } catch (PackageManager.NameNotFoundException e) {
                    // permission not defined on this Android version
                } catch (Throwable t) { ok = false; Log.w(TAG, "appop " + perm + " " + pkg, t); }
            }
            if (ok) sp.edit().putLong(key, pi.getLongVersionCode()).apply();
        }
    }
}
