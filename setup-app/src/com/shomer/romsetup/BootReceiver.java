package com.shomer.romsetup;

import android.app.AppOpsManager;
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
import android.provider.Settings;
import android.util.Log;

/**
 * Runs at every boot (and when a Shomer app is installed or updated). Each step is done once
 * (remembered in device-protected prefs), so a later choice by the user is not undone.
 * App ops are re-applied when an app's version changes, so updated apps get new grants too.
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
