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
                if (p >= 70) inject(v); // some shop sites never finish loading (trackers), so don't wait for onPageFinished
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                String sc = u.getScheme();
                if ("http".equals(sc) || "https".equals(sc)) return false; // stay inside: sign-in and payment pages too
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { }
                return true;
            }

            @Override
            public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) {
                for (int ms : new int[]{4000, 8000, 15000}) v.postDelayed(() -> inject(v), ms);
            }

            @Override
            public void onPageCommitVisible(WebView v, String url) { inject(v); }

            @Override
            public void onPageFinished(WebView v, String url) { inject(v); }
        });

        if (state != null) web.restoreState(state);
        else {
            final String url = getIntent().getStringExtra("url");
            if (url == null || !isShop(Uri.parse(url))) { finish(); return; }
            // take the newest cart script from the SmartCart site, so fixes reach the app without reinstalling;
            // the copy inside the app is the fallback
            new Thread(() -> {
                String js = fetch(MainActivity.SITE + "cart.js");
                if (js != null && js.contains("smartcart-pending")) cartJs = js;
                runOnUiThread(() -> web.loadUrl(url));
            }).start();
        }
    }

    // the cart script guards itself (window.__smartcartRunning), so injecting it more than once is harmless
    private void inject(WebView v) {
        String u = v.getUrl();
        if (u != null && isShop(Uri.parse(u)) && !cartJs.isEmpty()) v.evaluateJavascript(cartJs, null);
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
