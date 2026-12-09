package il.smartcart.app;

import android.app.Activity;
import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.net.Uri;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import androidx.credentials.ClearCredentialStateRequest;
import androidx.credentials.Credential;
import androidx.credentials.CredentialManager;
import androidx.credentials.CredentialManagerCallback;
import androidx.credentials.CustomCredential;
import androidx.credentials.GetCredentialRequest;
import androidx.credentials.GetCredentialResponse;
import androidx.credentials.exceptions.ClearCredentialException;
import androidx.credentials.exceptions.GetCredentialCancellationException;
import androidx.credentials.exceptions.GetCredentialException;
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption;
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential;
import org.json.JSONObject;
import java.util.concurrent.Executor;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import com.google.mlkit.vision.barcode.common.Barcode;
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions;
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** The SmartCart list and price comparison, loaded from the SmartCart site. */
public class MainActivity extends Activity {
    static final String SITE = BuildConfig.SITE_URL;
    private WebView web;
    private GeolocationPermissions.Callback geoCallback;
    private String geoOrigin;
    private PermissionRequest camRequest;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setGeolocationEnabled(true);
        s.setCacheMode(online() ? WebSettings.LOAD_DEFAULT : WebSettings.LOAD_CACHE_ELSE_NETWORK);
        web.addJavascriptInterface(new Bridge(), "SmartCartApp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (u.toString().startsWith(SITE)) return false;
                if (ShopActivity.isShop(u)) { openShop(u.toString()); return true; }
                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (Exception e) { }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (req.isForMainFrame()) v.loadUrl("file:///android_asset/offline.html");
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                if (hasLocation()) { callback.invoke(origin, true, false); return; }
                geoOrigin = origin; geoCallback = callback;
                requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION}, 7);
            }

            // the page's own camera scanner (used when the phone's scanner is not available)
            @Override
            public void onPermissionRequest(PermissionRequest req) {
                boolean video = false;
                for (String r : req.getResources()) if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r)) video = true;
                if (!video || !req.getOrigin().toString().startsWith(Uri.parse(SITE).getScheme() + "://" + Uri.parse(SITE).getHost())) { req.deny(); return; }
                if (hasCamera()) { req.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE}); return; }
                camRequest = req;
                requestPermissions(new String[]{Manifest.permission.CAMERA}, 8);
            }
        });
        if (state != null) web.restoreState(state);
        else web.loadUrl(SITE);
    }

    private boolean hasLocation() {
        return checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasCamera() {
        return checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        super.onRequestPermissionsResult(code, perms, results);
        if (code == 8 && camRequest != null) {
            if (hasCamera()) camRequest.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            else camRequest.deny();
            camRequest = null;
        }
        if (code == 7 && geoCallback != null) {
            geoCallback.invoke(geoOrigin, hasLocation(), false);
            geoCallback = null;
        }
    }

    private boolean online() {
        try {
            ConnectivityManager cm = (ConnectivityManager) getSystemService(CONNECTIVITY_SERVICE);
            NetworkInfo n = cm.getActiveNetworkInfo();
            return n != null && n.isConnected();
        } catch (Exception e) { return true; }
    }

    void openShop(String url) {
        startActivity(new Intent(this, ShopActivity.class).putExtra("url", url));
    }

    /**
     * Sign in with Google. Google does not allow its sign-in page inside a web view, so the app opens the
     * phone's own Google account picker and hands the page a Google ID token; the page signs in to the
     * SmartCart account (Firebase) with it, and the list syncs with the site.
     */
    void googleSignIn(String clientId) {
        if (clientId == null || clientId.isEmpty()) { sendToken(null, "no-client-id"); return; }
        final Handler h = new Handler(Looper.getMainLooper());
        Executor main = h::post;
        GetCredentialRequest req = new GetCredentialRequest.Builder()
            .addCredentialOption(new GetSignInWithGoogleOption.Builder(clientId).build())
            .build();
        CredentialManager.create(this).getCredentialAsync(this, req, new CancellationSignal(), main,
            new CredentialManagerCallback<GetCredentialResponse, GetCredentialException>() {
                @Override
                public void onResult(GetCredentialResponse r) {
                    Credential c = r.getCredential();
                    if (c instanceof CustomCredential && GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL.equals(c.getType())) {
                        try { sendToken(GoogleIdTokenCredential.createFrom(c.getData()).getIdToken(), null); }
                        catch (Exception e) { sendToken(null, "bad-credential"); }
                    } else sendToken(null, "unexpected-credential");
                }

                @Override
                public void onError(GetCredentialException e) {
                    sendToken(null, e instanceof GetCredentialCancellationException ? "cancel" : e.getType() + ": " + e.getMessage());
                }
            });
    }

    void sendToken(String token, String error) {
        web.evaluateJavascript("window.scGoogleToken&&scGoogleToken(" + JSONObject.quote(token == null ? "" : token)
            + "," + JSONObject.quote(error == null ? "" : error) + ")", null);
    }

    /**
     * Scan a product barcode with the phone's own scanner (Google code scanner: no camera permission needed,
     * the camera screen is Google Play services'). The page gets the number in scBarcode(code, error).
     */
    void scanBarcode() {
        try {
            GmsBarcodeScannerOptions o = new GmsBarcodeScannerOptions.Builder()
                .setBarcodeFormats(Barcode.FORMAT_EAN_13, Barcode.FORMAT_EAN_8, Barcode.FORMAT_UPC_A, Barcode.FORMAT_UPC_E, Barcode.FORMAT_CODE_128)
                .build();
            GmsBarcodeScanning.getClient(this, o).startScan()
                .addOnSuccessListener(b -> sendBarcode(b.getRawValue(), null))
                .addOnCanceledListener(() -> sendBarcode(null, "cancel"))
                .addOnFailureListener(e -> sendBarcode(null, "fail: " + e.getMessage()));
        } catch (Exception e) { sendBarcode(null, "fail: " + e.getMessage()); }
    }

    void sendBarcode(String code, String error) {
        web.evaluateJavascript("window.scBarcode&&scBarcode(" + JSONObject.quote(code == null ? "" : code)
            + "," + JSONObject.quote(error == null ? "" : error) + ")", null);
    }

    void googleSignOut() {
        Executor main = new Handler(Looper.getMainLooper())::post;
        CredentialManager.create(this).clearCredentialStateAsync(new ClearCredentialStateRequest(), new CancellationSignal(), main,
            new CredentialManagerCallback<Void, ClearCredentialException>() {
                @Override public void onResult(Void v) { }
                @Override public void onError(ClearCredentialException e) { }
            });
    }

    class Bridge {
        @JavascriptInterface
        public void googleSignIn(final String clientId) {
            runOnUiThread(() -> MainActivity.this.googleSignIn(clientId));
        }

        @JavascriptInterface
        public void googleSignOut() {
            runOnUiThread(() -> MainActivity.this.googleSignOut());
        }

        @JavascriptInterface
        public void openShop(final String url, final String name) {
            runOnUiThread(() -> MainActivity.this.openShop(url));
        }

        @JavascriptInterface
        public void scanBarcode() {
            runOnUiThread(() -> MainActivity.this.scanBarcode());
        }

        @JavascriptInterface
        public void reload() {
            runOnUiThread(() -> {
                web.getSettings().setCacheMode(online() ? WebSettings.LOAD_DEFAULT : WebSettings.LOAD_CACHE_ELSE_NETWORK);
                web.loadUrl(SITE);
            });
        }

        @JavascriptInterface
        public String version() { return BuildConfig.VERSION_NAME; }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
