package com.cyrille.secretaryia;

import android.os.Bundle;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(SecretaryNotifPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
