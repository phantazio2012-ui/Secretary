package com.cyrille.secretaryia;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** File d'attente persistante des messages captés (survit à la fermeture de l'application). */
final class SecretaryNotifStore {
    private static final String PREFS = "secretary_notif";
    private static final String KEY = "queue";
    private static final int MAX = 300;

    private SecretaryNotifStore() {}

    private static JSONArray lire(SharedPreferences p) {
        try {
            return new JSONArray(p.getString(KEY, "[]"));
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    static synchronized void add(Context c, JSONObject item) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSONArray cur = lire(p);
        cur.put(item);
        JSONArray out = cur;
        if (cur.length() > MAX) {
            out = new JSONArray();
            for (int i = cur.length() - MAX; i < cur.length(); i++) {
                out.put(cur.opt(i));
            }
        }
        p.edit().putString(KEY, out.toString()).apply();
    }

    /** Diagnostic : dernière notification vue (même ignorée) et état de connexion du service. */
    static void diag(Context c, String pkg, String motif) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        p.edit().putInt("diag_n", p.getInt("diag_n", 0) + 1).putString("diag_pkg", pkg).putLong("diag_t", System.currentTimeMillis())
            .putString("diag_motif", motif).apply();
    }

    static void connecte(Context c, boolean on) {
        c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putLong(on ? "conn_t" : "deconn_t", System.currentTimeMillis()).putBoolean("conn", on).apply();
    }

    static JSONObject etat(Context c) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSONObject o = new JSONObject();
        try {
            o.put("n", p.getInt("diag_n", 0));
            o.put("pkg", p.getString("diag_pkg", ""));
            o.put("t", p.getLong("diag_t", 0));
            o.put("motif", p.getString("diag_motif", ""));
            o.put("connecte", p.getBoolean("conn", false));
            o.put("conn_t", p.getLong("conn_t", 0));
        } catch (JSONException ignored) {
        }
        return o;
    }

    /** Renvoie tous les messages en attente et vide la file. */
    static synchronized JSONArray drain(Context c) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSONArray cur = lire(p);
        p.edit().putString(KEY, "[]").apply();
        return cur;
    }
}
