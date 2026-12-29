package ud6auo.fieldjournal;

import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
    private WebView web;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        web = new WebView(this);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowFileAccessFromFileURLs(true);
        settings.setAllowUniversalAccessFromFileURLs(true);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setBuiltInZoomControls(true);
        settings.setDisplayZoomControls(false);

        web.setWebViewClient(new WebViewClient());
        setContentView(web);

        String target = "file:///android_asset/phone_qso.html";
        Uri data = getIntent().getData();
        if (data != null && "radiolog".equals(data.getScheme())) {
            String addr = data.getQueryParameter("addr");
            String token = data.getQueryParameter("token");
            if (addr != null || token != null) {
                target += "?addr=" + Uri.encode(addr == null ? "" : addr)
                        + "&token=" + Uri.encode(token == null ? "" : token);
            }
        }
        web.loadUrl(target);
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }
}
