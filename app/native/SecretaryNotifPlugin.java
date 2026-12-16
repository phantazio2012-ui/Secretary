package com.cyrille.secretaryia;

import android.Manifest;
import android.content.ComponentName;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.Settings;
import android.text.TextUtils;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

import java.io.File;
import java.io.FileInputStream;
import java.text.Normalizer;
import java.util.Locale;

/** Pont entre l'interface web (JavaScript) et le service de lecture des notifications. */
@CapacitorPlugin(
    name = "SecretaryNotif",
    permissions = {
        @Permission(strings = { Manifest.permission.READ_SMS }, alias = "sms"),
        @Permission(strings = { Manifest.permission.READ_EXTERNAL_STORAGE }, alias = "storage")
    }
)
public class SecretaryNotifPlugin extends Plugin {

    private static SecretaryNotifPlugin instance;

    @Override
    public void load() {
        instance = this;
    }

    static void emit(JSObject data) {
        SecretaryNotifPlugin p = instance;
        if (p != null) {
            p.notifyListeners("message", data);
        }
    }

    @PluginMethod
    public void isEnabled(PluginCall call) {
        String flat = Settings.Secure.getString(getContext().getContentResolver(), "enabled_notification_listeners");
        boolean on = false;
        if (!TextUtils.isEmpty(flat)) {
            for (String s : flat.split(":")) {
                ComponentName cn = ComponentName.unflattenFromString(s);
                if (cn != null && getContext().getPackageName().equals(cn.getPackageName())) {
                    on = true;
                    break;
                }
            }
        }
        JSObject r = new JSObject();
        r.put("enabled", on);
        call.resolve(r);
    }

    @PluginMethod
    public void openSettings(PluginCall call) {
        Intent i = new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS");
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    @PluginMethod
    public void getDiag(PluginCall call) {
        JSObject r = new JSObject();
        try {
            r = new JSObject(SecretaryNotifStore.etat(getContext()).toString());
        } catch (Exception ignored) {
        }
        call.resolve(r);
    }

    @PluginMethod
    public void openBatterySettings(PluginCall call) {
        Intent i = new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    @PluginMethod
    public void openAppInfo(PluginCall call) {
        Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getContext().getPackageName()));
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    @PluginMethod
    public void getPending(PluginCall call) {
        JSObject r = new JSObject();
        r.put("items", SecretaryNotifStore.drain(getContext()));
        call.resolve(r);
    }

    @PluginMethod
    public void openApp(PluginCall call) {
        String pkg = call.getString("package");
        if (pkg == null || pkg.isEmpty()) {
            call.reject("package manquant");
            return;
        }
        Intent i = getContext().getPackageManager().getLaunchIntentForPackage(pkg);
        if (i == null) {
            call.reject("Application introuvable");
            return;
        }
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        getContext().startActivity(i);
        call.resolve();
    }

    // ---------- Recherche dans les données du téléphone ----------

    private static String norm(String s) {
        if (s == null) return "";
        return Normalizer.normalize(s.toLowerCase(Locale.ROOT), Normalizer.Form.NFD).replaceAll("\\p{M}", "");
    }

    private static boolean tousLesMots(String texteNorm, String[] mots) {
        for (String m : mots) {
            if (!texteNorm.contains(m)) return false;
        }
        return true;
    }

    @PluginMethod
    public void filesAccess(PluginCall call) {
        boolean ok;
        if (Build.VERSION.SDK_INT >= 30) {
            ok = Environment.isExternalStorageManager();
        } else {
            ok = getPermissionState("storage") == PermissionState.GRANTED;
        }
        JSObject r = new JSObject();
        r.put("ok", ok);
        call.resolve(r);
    }

    @PluginMethod
    public void openFilesAccess(PluginCall call) {
        if (Build.VERSION.SDK_INT >= 30) {
            Intent i;
            try {
                i = new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:" + getContext().getPackageName()));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                getContext().startActivity(i);
            } catch (Exception e) {
                i = new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                getContext().startActivity(i);
            }
            call.resolve();
        } else {
            requestPermissionForAlias("storage", call, "filesCb");
        }
    }

    @PermissionCallback
    private void filesCb(PluginCall call) {
        call.resolve();
    }

    @PluginMethod
    public void searchFiles(final PluginCall call) {
        final String[] mots = norm(call.getString("keyword", "")).trim().split("\\s+");
        final int max = call.getInt("max", 40);
        new Thread(new Runnable() {
            @Override
            public void run() {
                JSArray out = new JSArray();
                int[] visites = { 0 };
                try {
                    marcher(Environment.getExternalStorageDirectory(), mots, out, max, visites, 0);
                } catch (Exception ignored) {
                }
                JSObject r = new JSObject();
                r.put("files", out);
                r.put("visited", visites[0]);
                call.resolve(r);
            }
        }).start();
    }

    private static boolean estTexte(String nom) {
        String n = nom.toLowerCase(Locale.ROOT);
        return n.endsWith(".txt") || n.endsWith(".md") || n.endsWith(".csv") || n.endsWith(".json") || n.endsWith(".html")
            || n.endsWith(".xml") || n.endsWith(".log") || n.endsWith(".vcf") || n.endsWith(".ics");
    }

    private void marcher(File dir, String[] mots, JSArray out, int max, int[] visites, int profondeur) {
        if (profondeur > 8 || out.length() >= max || visites[0] > 80000) return;
        File[] liste = dir.listFiles();
        if (liste == null) return;
        for (File f : liste) {
            if (out.length() >= max || visites[0] > 80000) return;
            String nom = f.getName();
            if (nom.startsWith(".")) continue;
            visites[0]++;
            if (f.isDirectory()) {
                if (profondeur == 0 && nom.equals("Android")) continue;
                marcher(f, mots, out, max, visites, profondeur + 1);
                continue;
            }
            String snippet = "";
            boolean trouve = tousLesMots(norm(nom), mots);
            if (!trouve && estTexte(nom) && f.length() <= 1024 * 1024) {
                try {
                    byte[] b = new byte[(int) f.length()];
                    FileInputStream in = new FileInputStream(f);
                    int lu = 0;
                    while (lu < b.length) {
                        int n = in.read(b, lu, b.length - lu);
                        if (n < 0) break;
                        lu += n;
                    }
                    in.close();
                    String txt = norm(new String(b, 0, lu, "UTF-8"));
                    if (tousLesMots(txt, mots)) {
                        int i = Math.max(0, txt.indexOf(mots[0]));
                        snippet = txt.substring(Math.max(0, i - 60), Math.min(txt.length(), i + 140)).replaceAll("\\s+", " ");
                        trouve = true;
                    }
                } catch (Exception ignored) {
                }
            }
            if (trouve) {
                JSObject o = new JSObject();
                o.put("name", nom);
                o.put("path", f.getParent());
                o.put("size", f.length());
                o.put("modified", f.lastModified());
                o.put("snippet", snippet);
                out.put(o);
            }
        }
    }

    @PluginMethod
    public void searchSms(PluginCall call) {
        if (getPermissionState("sms") != PermissionState.GRANTED) {
            requestPermissionForAlias("sms", call, "smsCb");
            return;
        }
        lireSms(call);
    }

    @PermissionCallback
    private void smsCb(PluginCall call) {
        if (getPermissionState("sms") != PermissionState.GRANTED) {
            call.reject("Permission SMS refusée");
            return;
        }
        lireSms(call);
    }

    private void lireSms(PluginCall call) {
        String[] mots = norm(call.getString("keyword", "")).trim().split("\\s+");
        int max = call.getInt("max", 30);
        JSArray out = new JSArray();
        Cursor c = null;
        try {
            c = getContext().getContentResolver().query(Uri.parse("content://sms"),
                new String[] { "address", "body", "date", "type" }, null, null, "date DESC");
            int n = 0;
            while (c != null && c.moveToNext() && out.length() < max && n < 6000) {
                n++;
                String adr = c.getString(0), corps = c.getString(1);
                if (tousLesMots(norm(adr + " " + corps), mots)) {
                    JSObject o = new JSObject();
                    o.put("address", adr);
                    o.put("body", corps);
                    o.put("date", c.getLong(2));
                    o.put("type", c.getInt(3));
                    out.put(o);
                }
            }
        } catch (Exception e) {
            call.reject("Lecture des SMS impossible : " + e.getMessage());
            return;
        } finally {
            if (c != null) c.close();
        }
        JSObject r = new JSObject();
        r.put("sms", out);
        call.resolve(r);
    }
}
