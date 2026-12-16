package com.cyrille.secretaryia;

import android.app.Notification;
import android.os.Bundle;
import android.os.Parcelable;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import com.getcapacitor.JSObject;

import org.json.JSONObject;

import java.util.HashMap;
import java.util.Map;

/**
 * Capte les notifications des messageries (WhatsApp, Telegram, SMS...) et les met en file d'attente.
 * Seul le texte des notifications est lu : aucune base privée d'une autre application n'est ouverte.
 */
public class SecretaryListenerService extends NotificationListenerService {

    private static final Map<String, String> APPS = new HashMap<>();

    static {
        APPS.put("com.whatsapp", "WhatsApp");
        APPS.put("com.whatsapp.w4b", "WhatsApp Business");
        APPS.put("org.telegram.messenger", "Telegram");
        APPS.put("org.telegram.messenger.web", "Telegram");
        APPS.put("org.thunderdog.challegram", "Telegram");
        APPS.put("com.facebook.orca", "Messenger");
        APPS.put("org.thoughtcrime.securesms", "Signal");
        APPS.put("com.google.android.apps.messaging", "SMS");
        APPS.put("com.samsung.android.messaging", "SMS");
        APPS.put("com.android.mms", "SMS");
        APPS.put("com.instagram.android", "Instagram");
        APPS.put("com.discord", "Discord");
        APPS.put("com.viber.voip", "Viber");
        APPS.put("com.skype.raider", "Skype");
        APPS.put("com.tencent.mm", "WeChat");
        APPS.put("com.microsoft.teams", "Teams");
        APPS.put("com.Slack", "Slack");
        APPS.put("com.linkedin.android", "LinkedIn");
        APPS.put("com.snapchat.android", "Snapchat");
        APPS.put("com.google.android.gm", "Gmail");
        APPS.put("com.google.android.gm.lite", "Gmail");
        APPS.put("com.microsoft.office.outlook", "Outlook");
        APPS.put("com.yahoo.mobile.client.android.mail", "Yahoo Mail");
        APPS.put("com.samsung.android.email.provider", "E-mail");
    }

    private final Map<String, String> derniers = new HashMap<>();

    @Override
    public void onListenerConnected() {
        SecretaryNotifStore.connecte(this, true);
    }

    @Override
    public void onListenerDisconnected() {
        SecretaryNotifStore.connecte(this, false);
        try {
            if (android.os.Build.VERSION.SDK_INT >= 24) {
                requestRebind(new android.content.ComponentName(this, SecretaryListenerService.class));
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        try {
            String motif = traiter(sbn);
            SecretaryNotifStore.diag(this, sbn.getPackageName(), motif);
        } catch (Exception ignored) {
            // Une notification inattendue ne doit jamais faire planter le service.
        }
    }

    private static String s(CharSequence c) {
        return c == null ? "" : c.toString().trim();
    }

    private String traiter(StatusBarNotification sbn) throws Exception {
        String pkg = sbn.getPackageName();
        String app = APPS.get(pkg);
        if (pkg.equals(getPackageName())) app = "Test";
        if (app == null) return "application non suivie";

        Notification n = sbn.getNotification();
        if (n == null) return "vide";
        if ((n.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return "résumé de groupe";
        if ((n.flags & Notification.FLAG_ONGOING_EVENT) != 0) return "notification permanente";

        Bundle e = n.extras;
        if (e == null) return "sans contenu";

        String title = s(e.getCharSequence(Notification.EXTRA_TITLE));
        String text = s(e.getCharSequence(Notification.EXTRA_TEXT));
        String big = s(e.getCharSequence(Notification.EXTRA_BIG_TEXT));
        String compte = s(e.getCharSequence(Notification.EXTRA_SUB_TEXT));
        if (big.length() > text.length()) text = big;

        String auteur = "";
        Parcelable[] msgs = e.getParcelableArray(Notification.EXTRA_MESSAGES);
        if (msgs != null && msgs.length > 0 && msgs[msgs.length - 1] instanceof Bundle) {
            Bundle b = (Bundle) msgs[msgs.length - 1];
            String t = s(b.getCharSequence("text"));
            if (!t.isEmpty()) text = t;
            auteur = s(b.getCharSequence("sender"));
        }

        String convTitle = s(e.getCharSequence(Notification.EXTRA_CONVERSATION_TITLE));
        boolean groupe = e.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION, false) || !convTitle.isEmpty();
        if (groupe && !convTitle.isEmpty()) title = convTitle;

        if (text.isEmpty()) return "sans texte";

        // Évite les doublons quand une même notification est mise à jour sans nouveau message.
        String sig = pkg + "|" + title + "|" + text;
        String cle = sbn.getKey();
        if (sig.equals(derniers.get(cle))) return "doublon";
        if (derniers.size() > 200) derniers.clear();
        derniers.put(cle, sig);

        JSONObject o = new JSONObject();
        o.put("id", pkg + ":" + sbn.getPostTime() + ":" + Math.abs(sig.hashCode()));
        o.put("pkg", pkg);
        o.put("app", app);
        o.put("title", title);
        o.put("auteur", auteur);
        o.put("compte", compte.contains("@") ? compte : "");
        o.put("text", text);
        o.put("groupe", groupe);
        o.put("time", sbn.getPostTime());

        SecretaryNotifStore.add(this, o);
        SecretaryNotifPlugin.emit(new JSObject(o.toString()));
        return "captée (" + app + ")";
    }
}
