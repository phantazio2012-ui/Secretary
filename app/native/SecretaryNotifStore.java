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

    /** Renvoie tous les messages en attente et vide la file. */
    static synchronized JSONArray drain(Context c) {
        SharedPreferences p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSONArray cur = lire(p);
        p.edit().putString(KEY, "[]").apply();
        return cur;
    }
}
