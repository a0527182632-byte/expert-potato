package il.smartcart.app;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * The store's own website (Rami Levy, Mehadrin Online) inside the app.
 * The user signs in by himself; after each page load the app runs the same
 * cart script as the SmartCart Chrome extension. The script acts only when the
 * page was opened from SmartCart (#smartcart=...) or an order is pending in this
 * tab, never reads passwords and never touches payment.
 */
public class ShopActivity extends Activity {
    static final String[] SHOP_HOSTS = {"rami-levy.co.il", "mehadrinonline.co.il", "expressmehadrin.co.il", "hazi-hinam.co.il", "shufersal.co.il", "victoryonline.co.il", "yochananof.co.il", "carrefour.co.il", "ybitan.co.il"};
    private WebView web;
    private ProgressBar bar;
    private volatile String cartJs = "";
    private boolean seeded = false; // the list is handed over once per opened store

    static boolean isShop(Uri u) {
        String h = u.getHost();
        if (h == null || !"https".equals(u.getScheme())) return false;
        for (String s : SHOP_HOSTS) if (h.equals(s) || h.endsWith("." + s)) return true;
        return false;
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics());
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        try (InputStream in = getAssets().open("cart.js")) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[8192];
            int n;
            while ((n = in.read(b)) > 0) o.write(b, 0, n);
            cartJs = new String(o.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception e) { }

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);

        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setBackgroundColor(Color.parseColor("#0a8f55"));
        top.setPadding(dp(12), dp(6), dp(12), dp(6));
        TextView title = new TextView(this);
        title.setText("SmartCart · מילוי עגלה");
        title.setTextColor(Color.WHITE);
        title.setTextSize(16);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        Button back = new Button(this);
        back.setText("חזרה לרשימה");
        back.setAllCaps(false);
        back.setOnClickListener(v -> finish());
        top.addView(back);
        root.addView(top, new LinearLayout.LayoutParams(-1, -2));

        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        root.addView(bar, new LinearLayout.LayoutParams(-1, dp(3)));

        web = new WebView(this);
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setJavaScriptCanOpenWindowsAutomatically(true);
        s.setSupportMultipleWindows(false);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView v, int p) {
                bar.setProgress(p);
                bar.setVisibility(p >= 100 ? View.GONE : View.VISIBLE);
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                String sc = u.getScheme();
                if ("http".equals(sc) || "https".equals(sc)) return false; // stay inside: sign-in and payment pages too
                // a store's phone site may try to send the user to its own app (intent:// or market://):
                // stay in SmartCart and use the web address the store gives as the fallback, if any
                if ("intent".equals(sc)) {
                    try {
                        String fb = Intent.parseUri(u.toString(), Intent.URI_INTENT_SCHEME).getStringExtra("browser_fallback_url");
                        if (fb != null && fb.startsWith("http")) v.loadUrl(fb);
                    } catch (Exception e) { }
                    return true;
                }
                if ("market".equals(sc)) return true;
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                // the store did not open (no internet, the site is down, or blocked by a filter): say so instead of a blank screen
                if (req.isForMainFrame()) showError(v, req.getUrl().toString(), String.valueOf(err.getDescription()));
            }

            @Override
            public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) {
                // some shop sites never finish loading (trackers), so also try a few times after the page starts
                for (int ms : new int[]{3000, 6000, 10000, 15000, 25000}) v.postDelayed(() -> inject(v), ms);
            }

            @Override
            public void onPageFinished(WebView v, String url) { inject(v); }
        });

        if (state != null) web.restoreState(state);
        else {
            final String url = getIntent().getStringExtra("url");
            if (url == null || !isShop(Uri.parse(url))) { finish(); return; }
            // take the newest cart script from the SmartCart site, so fixes reach the app without reinstalling;
            // the copy inside the app is the fallback
            // the store opens right away; the cart script is injected a few seconds later, by then the newest copy is here
            web.loadUrl(url);
            new Thread(() -> {
                String js = fetch(MainActivity.SITE + "cart.js");
                if (js != null && js.contains("smartcart-pending")) cartJs = js;
            }).start();
        }
    }

    // the cart script guards itself (window.__smartcartRunning), so injecting it more than once is harmless
    // a shop's bot check page reloads itself when a script is added to it, so the cart script goes in only once
    // the store's own app is up (Rami Levy: Nuxt, Self Point: AngularJS) or the page has fully loaded
    private static final String READY_JS = "(function(){try{return !!(window.$nuxt&&window.$nuxt.$store)||!!(window.angular&&document.querySelector('[ng-app],.ng-scope'))"
        + "||(!/rami-levy\\.co\\.il$/.test(location.hostname)&&document.readyState==='complete')}catch(e){return false}})()";

    private void inject(WebView v) {
        String u = v.getUrl();
        if (u == null || !isShop(Uri.parse(u)) || cartJs.isEmpty()) return;
        v.evaluateJavascript(READY_JS, r -> { if ("true".equals(r)) v.evaluateJavascript(seedJs() + cartJs, null); });
    }

    // the store may redirect and drop the #smartcart= part of the link before the script runs,
    // so hand the list to the page's session storage directly (the cart script reads it from there)
    private String seedJs() {
        String url = getIntent().getStringExtra("url");
        int i = url == null ? -1 : url.indexOf("#smartcart=");
        if (i < 0 || seeded) return "";
        seeded = true;
        String b = url.substring(i + 11).replaceAll("[^A-Za-z0-9_-]", "");
        return "try{if(!/smartcart=/.test(location.hash)){"
            + "sessionStorage.setItem('smartcart-pending',decodeURIComponent(escape(atob('" + b + "'.replace(/-/g,'+').replace(/_/g,'/')))));"
            + "sessionStorage.setItem('smartcart-pending-ts',String(Date.now()))}}catch(e){}\n";
    }

    private void showError(WebView v, String url, String why) {
        String u = url.replace("&", "&amp;").replace("\"", "&quot;").replace("<", "&lt;");
        String w = why == null ? "" : why.replace("&", "&amp;").replace("<", "&lt;");
        String html = "<!doctype html><html dir=rtl lang=he><meta name=viewport content='width=device-width,initial-scale=1'>"
            + "<body style='font:17px/1.6 sans-serif;padding:24px;color:#1d2433'>"
            + "<h2 style='margin:0 0 8px'>האתר של החנות לא נפתח</h2>"
            + "<p>בדקו שיש אינטרנט ונסו שוב. אם זה חוזר, ייתכן שהאתר חסום בסינון של הטלפון.</p>"
            + "<p><a href=\"" + u + "\" style='display:inline-block;background:#0a8f55;color:#fff;padding:10px 18px;border-radius:10px;text-decoration:none'>לנסות שוב</a></p>"
            + "<p style='color:#667;font-size:13px'>" + w + "</p></body></html>";
        v.loadDataWithBaseURL(null, html, "text/html", "utf-8", null);
    }

    private static String fetch(String u) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(5000);
            c.setUseCaches(false);
            if (c.getResponseCode() != 200) return null;
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream o = new ByteArrayOutputStream();
                byte[] b = new byte[8192];
                int n;
                while ((n = in.read(b)) > 0) o.write(b, 0, n);
                return new String(o.toByteArray(), StandardCharsets.UTF_8);
            }
        } catch (Exception e) { return null; }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
