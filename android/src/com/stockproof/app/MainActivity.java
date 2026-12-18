package com.stockproof.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.ImageDecoder;
import android.graphics.Matrix;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.text.InputType;
import android.util.Base64;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.DownloadListener;
import android.webkit.JsResult;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity implements StockProofBridge.Host {
    public static final String DEFAULT_SERVER_URL = "http://127.0.0.1:8780";
    private static final String PREFS_NAME = "stockproof_prefs";
    private static final String KEY_SERVER_URL = "server_url";
    private static final String KEY_ONBOARDING_DONE = "onboarding_done";
    private static final String KEY_PENDING_SCAN_PATH = "pending_scan_path";
    private static final String KEY_PENDING_SCAN_TARGET = "pending_scan_target";
    private static final int REQ_FILE_CHOOSER = 1001;
    private static final int REQ_CAMERA_PERMISSION = 1002;
    private static final int REQ_CAMERA_SCAN = 1003;
    private static final int REQ_CAMERA_SCAN_PERMISSION = 1004;
    private static final int REQ_VOICE_PERMISSION = 1005;
    private static final int REQ_VOICE_INPUT = 1006;
    private static final int MAX_SCAN_EDGE_PX = 2400;

    private static final String[][] INDIAN_LANGUAGES = {
            {"en-IN", "English (India)"},
            {"hi-IN", "Hindi - हिन्दी"},
            {"bn-IN", "Bengali - বাংলা"},
            {"te-IN", "Telugu - తెలుగు"},
            {"mr-IN", "Marathi - मराठी"},
            {"ta-IN", "Tamil - தமிழ்"},
            {"gu-IN", "Gujarati - ગુજરાતી"},
            {"kn-IN", "Kannada - ಕನ್ನಡ"},
            {"ml-IN", "Malayalam - മലയാളം"},
            {"pa-IN", "Punjabi - ਪੰਜਾਬੀ"},
            {"or-IN", "Odia - ଓଡ଼ିଆ"},
            {"as-IN", "Assamese - অসমীয়া"},
            {"ur-IN", "Urdu - اردو"}
    };

    private static final String BLOB_HOOK_JS =
            "(function(){"
            + "if (window.__spAndroidHooked || !window.StockProofAndroid) return;"
            + "window.__spAndroidHooked = true;"
            + "var spBlobs = new Map();"
            + "var origCreate = URL.createObjectURL;"
            + "URL.createObjectURL = function(obj) {"
            + "  var u = origCreate.call(URL, obj);"
            + "  if (obj instanceof Blob) spBlobs.set(u, obj);"
            + "  return u;"
            + "};"
            + "var origRevoke = URL.revokeObjectURL;"
            + "URL.revokeObjectURL = function(u) {"
            + "  setTimeout(function(){ spBlobs.delete(u); origRevoke.call(URL, u); }, 5000);"
            + "};"
            + "function saveFromUrl(url, name) {"
            + "  var blob = spBlobs.get(url);"
            + "  if (!blob) return false;"
            + "  var reader = new FileReader();"
            + "  reader.onloadend = function(){"
            + "    var res = String(reader.result || '');"
            + "    var idx = res.indexOf(',');"
            + "    if (idx >= 0) {"
            + "      window.StockProofAndroid.saveExport(name || 'stockproof-export.bin', blob.type || 'application/octet-stream', res.slice(idx + 1));"
            + "    }"
            + "  };"
            + "  reader.readAsDataURL(blob);"
            + "  return true;"
            + "}"
            + "document.addEventListener('click', function(ev) {"
            + "  var a = ev.target && ev.target.closest ? ev.target.closest('a[download]') : null;"
            + "  if (!a || !a.href || !a.href.startsWith('blob:')) return;"
            + "  if (saveFromUrl(a.href, a.getAttribute('download'))) ev.preventDefault();"
            + "}, true);"
            + "var origClick = HTMLAnchorElement.prototype.click;"
            + "HTMLAnchorElement.prototype.click = function() {"
            + "  if (this.href && this.href.startsWith('blob:') && this.download && saveFromUrl(this.href, this.download)) {"
            + "    return;"
            + "  }"
            + "  return origClick.apply(this, arguments);"
            + "};"
            + "})();";

    private static final String[] ONBOARDING_TITLES = {
            "Rebuild stock evidence you can prove",
            "Three stages on one evidence engine",
            "Capture invoices, counts and returns",
            "Connect to your local StockProof engine"
    };

    private static final String[] ONBOARDING_BODIES = {
            "StockProof reconstructs packaged-goods balances from opening counts, supplier invoices, sales registers and physical supplier returns.\n\nEvery counted number links back to its source line, excerpt and SHA-256 checksum. Quantities only; insurers and surveyors decide coverage and payout.",
            "1. Stock Ledger: upload weekly purchase and sales records before an incident.\n\n2. Cover Check: compare documented stock value at invoice cost against your policy sum insured.\n\n3. Claim Pack and Surveyor Review: seal immutable SHA-256 versions, run GSTR-2B coverage checks, record damage/salvage splits and issue expiring DPDP-consented review links.",
            "Upload CSV, UTF-8 TXT, PDF, PNG, JPEG or GSTR-2B CSV/XLSX files from your phone, or capture a return slip directly with your camera.\n\nAll OCR, catalog matching and vault sealing run locally on your workstation engine over loopback.",
            "StockProof connects securely over loopback (http://127.0.0.1:8780 via adb reverse) or an https:// host. Run the live connection check below, then open the workspace."
    };

    private WebView webView;
    private StockProofBridge bridge;
    private TextView statusBadge;
    private ProgressBar progressBar;
    private LinearLayout errorOverlay;
    private TextView errorDetailText;

    // Onboarding views
    private LinearLayout onboardingOverlay;
    private TextView obStepLabel;
    private TextView obTitle;
    private TextView obBody;
    private TextView obActionStatus;
    private Button obActionBtn;
    private Button obBackBtn;
    private Button obNextBtn;
    private int onboardingStep = 0;

    private ValueCallback<Uri[]> filePathCallback;
    private Uri pendingCameraUri;
    private File pendingScanFile;
    private String pendingScanTarget = "claim";
    private final ExecutorService ioPool = Executors.newSingleThreadExecutor();
    private String serverUrl;
    private boolean mainFrameFailed = false;
    private AlertDialog activeJsDialog;
    private int progressEpoch = 0;
    private TextToSpeech ttsEngine;
    private boolean ttsReady = false;
    private String pendingTtsText = null;
    private String pendingTtsLang = "en-IN";
    private String pendingVoiceLang = "en-IN";

    public static boolean isSafeServerUrl(String candidate) {
        if (candidate == null) {
            return false;
        }
        String trimmed = candidate.trim();
        if (trimmed.isEmpty() || trimmed.length() > 200) {
            return false;
        }
        for (int i = 0; i < trimmed.length(); i++) {
            char ch = trimmed.charAt(i);
            int type = Character.getType(ch);
            if (ch < 32 || type == Character.CONTROL || type == Character.FORMAT) {
                return false;
            }
        }
        try {
            URI uri = new URI(trimmed);
            String scheme = uri.getScheme();
            String host = uri.getHost();
            if (scheme == null || host == null) {
                return false;
            }
            String s = scheme.toLowerCase(Locale.US);
            String h = host.toLowerCase(Locale.US);
            if (s.equals("https")) {
                return true;
            }
            return s.equals("http") && (h.equals("127.0.0.1") || h.equals("localhost"));
        } catch (Exception exc) {
            return false;
        }
    }

    private int dp(int value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics()));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WebView.setWebContentsDebuggingEnabled(true);

        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        serverUrl = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL);
        if (!isSafeServerUrl(serverUrl)) {
            serverUrl = DEFAULT_SERVER_URL;
        }
        applyIntentExtras(getIntent());

        bridge = new StockProofBridge(this, this);
        setContentView(buildRootLayout());
        configureWebView();

        boolean done = prefs.getBoolean(KEY_ONBOARDING_DONE, false);
        boolean forceOb = getIntent() != null && getIntent().getBooleanExtra("force_onboarding", false);
        boolean skipOb = getIntent() != null && getIntent().getBooleanExtra("skip_onboarding", false);
        if (skipOb) {
            markOnboardingDone();
            done = true;
        }
        if (forceOb || !done) {
            showOnboarding(0);
        } else {
            loadWorkspace();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        boolean serverChanged = applyIntentExtras(intent);
        if (intent != null && intent.getBooleanExtra("force_onboarding", false)) {
            showOnboarding(0);
            return;
        }
        if (serverChanged && onboardingOverlay.getVisibility() != View.VISIBLE) {
            loadWorkspace();
        }
    }

    private boolean applyIntentExtras(Intent intent) {
        if (intent == null) {
            return false;
        }
        String extraUrl = intent.getStringExtra("server_url");
        if (extraUrl != null) {
            if (isSafeServerUrl(extraUrl)) {
                serverUrl = extraUrl.trim();
                getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                        .edit()
                        .putString(KEY_SERVER_URL, serverUrl)
                        .apply();
                return true;
            } else {
                Toast.makeText(this, "Rejected unsafe server URL.", Toast.LENGTH_SHORT).show();
            }
        }
        return false;
    }

    private void markOnboardingDone() {
        getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                .edit()
                .putBoolean(KEY_ONBOARDING_DONE, true)
                .apply();
    }

    private View buildRootLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0A0E1A"));
        if (Build.VERSION.SDK_INT >= 30) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets bars = insets.getInsets(
                        android.view.WindowInsets.Type.systemBars()
                                | android.view.WindowInsets.Type.displayCutout());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return android.view.WindowInsets.CONSUMED;
            });
        } else {
            root.setFitsSystemWindows(true);
        }

        // Top native toolbar
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackgroundColor(Color.parseColor("#111728"));
        bar.setPadding(dp(10), dp(8), dp(8), dp(8));

        LinearLayout titleWrap = new LinearLayout(this);
        titleWrap.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        titleWrap.setLayoutParams(titleLp);

        TextView title = new TextView(this);
        title.setText("StockProof");
        title.setSingleLine(true);
        title.setTextColor(Color.parseColor("#F1F5F9"));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        title.setTypeface(title.getTypeface(), android.graphics.Typeface.BOLD);

        statusBadge = new TextView(this);
        statusBadge.setText("Ready");
        statusBadge.setSingleLine(true);
        statusBadge.setTextColor(Color.parseColor("#94A3B8"));
        statusBadge.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);

        titleWrap.addView(title);
        titleWrap.addView(statusBadge);
        bar.addView(titleWrap);

        Button scanBtn = makeBarButton("Scan", v -> requestCameraScan("claim"));
        scanBtn.setBackground(makeRoundedDrawable("#42A5F5", "#42A5F5", 8));
        scanBtn.setTextColor(Color.parseColor("#0A0E1A"));
        scanBtn.setTypeface(scanBtn.getTypeface(), android.graphics.Typeface.BOLD);
        bar.addView(scanBtn);
        bar.addView(makeBarButton("Guide", v -> showOnboarding(0)));
        bar.addView(makeBarButton("Exports", v -> showExportsDialog()));
        Button menuBtn = makeBarButton("Menu", v -> showAppMenuDialog());
        menuBtn.setBackground(makeRoundedDrawable("#1D233A", "#42A5F5", 8));
        menuBtn.setTextColor(Color.parseColor("#E2E8F0"));
        bar.addView(menuBtn);

        root.addView(bar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setIndeterminate(false);
        progressBar.setMax(100);
        progressBar.setVisibility(View.GONE);
        root.addView(progressBar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(4)));

        FrameLayout contentFrame = new FrameLayout(this);
        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#0A0E1A"));
        contentFrame.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // Native offline/error recovery overlay
        errorOverlay = new LinearLayout(this);
        errorOverlay.setOrientation(LinearLayout.VERTICAL);
        errorOverlay.setGravity(Gravity.CENTER);
        errorOverlay.setBackgroundColor(Color.parseColor("#0A0E1A"));
        errorOverlay.setPadding(dp(24), dp(24), dp(24), dp(24));
        errorOverlay.setVisibility(View.GONE);

        TextView errTitle = new TextView(this);
        errTitle.setText("StockProof engine unreachable");
        errTitle.setTextColor(Color.parseColor("#F1F5F9"));
        errTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        errTitle.setTypeface(errTitle.getTypeface(), android.graphics.Typeface.BOLD);
        errTitle.setGravity(Gravity.CENTER);

        errorDetailText = new TextView(this);
        errorDetailText.setText("Start the local StockProof server and run adb reverse tcp:8780 tcp:8780, then tap Retry.");
        errorDetailText.setTextColor(Color.parseColor("#94A3B8"));
        errorDetailText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        errorDetailText.setGravity(Gravity.CENTER);
        errorDetailText.setPadding(0, dp(10), 0, dp(18));

        LinearLayout errActions = new LinearLayout(this);
        errActions.setOrientation(LinearLayout.HORIZONTAL);
        errActions.setGravity(Gravity.CENTER);

        Button retryBtn = makeActionButton("Retry", "#42A5F5", "#0A0E1A", v -> loadWorkspace());
        Button cfgBtn = makeActionButton("Server URL", "#1E293B", "#E2E8F0", v -> showServerDialog());
        LinearLayout.LayoutParams cfgLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cfgLp.leftMargin = dp(10);
        cfgBtn.setLayoutParams(cfgLp);

        errActions.addView(retryBtn);
        errActions.addView(cfgBtn);
        errorOverlay.addView(errTitle);
        errorOverlay.addView(errorDetailText);
        errorOverlay.addView(errActions);

        contentFrame.addView(errorOverlay, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // First-run onboarding overlay
        onboardingOverlay = buildOnboardingOverlay();
        onboardingOverlay.setVisibility(View.GONE);
        contentFrame.addView(onboardingOverlay, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        root.addView(contentFrame, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        return root;
    }

    private LinearLayout buildOnboardingOverlay() {
        LinearLayout wrap = new LinearLayout(this);
        wrap.setOrientation(LinearLayout.VERTICAL);
        wrap.setBackgroundColor(Color.parseColor("#0A0E1A"));
        wrap.setPadding(dp(20), dp(20), dp(20), dp(20));

        LinearLayout topRow = new LinearLayout(this);
        topRow.setOrientation(LinearLayout.HORIZONTAL);
        topRow.setGravity(Gravity.CENTER_VERTICAL);

        obStepLabel = new TextView(this);
        obStepLabel.setTextColor(Color.parseColor("#42A5F5"));
        obStepLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        obStepLabel.setTypeface(obStepLabel.getTypeface(), android.graphics.Typeface.BOLD);
        obStepLabel.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        Button skipBtn = makeBarButton("Skip", v -> finishOnboarding());
        topRow.addView(obStepLabel);
        topRow.addView(skipBtn);
        wrap.addView(topRow);

        ScrollView scroll = new ScrollView(this);
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundColor(Color.parseColor("#111728"));
        card.setPadding(dp(20), dp(22), dp(20), dp(22));

        obTitle = new TextView(this);
        obTitle.setTextColor(Color.parseColor("#F8FAFC"));
        obTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 21);
        obTitle.setTypeface(obTitle.getTypeface(), android.graphics.Typeface.BOLD);

        obBody = new TextView(this);
        obBody.setTextColor(Color.parseColor("#CBD5E1"));
        obBody.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        obBody.setLineSpacing(dp(4), 1.0f);
        obBody.setPadding(0, dp(14), 0, dp(18));

        obActionStatus = new TextView(this);
        obActionStatus.setTextColor(Color.parseColor("#94A3B8"));
        obActionStatus.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        obActionStatus.setPadding(0, 0, 0, dp(10));
        obActionStatus.setVisibility(View.GONE);

        obActionBtn = makeActionButton("", "#1E293B", "#E2E8F0", v -> handleOnboardingAction());
        obActionBtn.setVisibility(View.GONE);

        card.addView(obTitle);
        card.addView(obBody);
        card.addView(obActionStatus);
        card.addView(obActionBtn);
        scroll.addView(card);

        LinearLayout.LayoutParams scrollLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        scrollLp.topMargin = dp(16);
        scrollLp.bottomMargin = dp(16);
        wrap.addView(scroll, scrollLp);

        LinearLayout navRow = new LinearLayout(this);
        navRow.setOrientation(LinearLayout.HORIZONTAL);
        navRow.setGravity(Gravity.CENTER_VERTICAL);

        obBackBtn = makeActionButton("Back", "#1E293B", "#E2E8F0", v -> {
            if (onboardingStep > 0) {
                showOnboarding(onboardingStep - 1);
            }
        });

        View spacer = new View(this);
        spacer.setLayoutParams(new LinearLayout.LayoutParams(0, dp(1), 1f));

        obNextBtn = makeActionButton("Next", "#42A5F5", "#0A0E1A", v -> {
            if (onboardingStep < ONBOARDING_TITLES.length - 1) {
                showOnboarding(onboardingStep + 1);
            } else {
                finishOnboarding();
            }
        });

        navRow.addView(obBackBtn);
        navRow.addView(spacer);
        navRow.addView(obNextBtn);
        wrap.addView(navRow);
        return wrap;
    }

    private void showOnboarding(int step) {
        onboardingStep = Math.max(0, Math.min(step, ONBOARDING_TITLES.length - 1));
        onboardingOverlay.setVisibility(View.VISIBLE);
        errorOverlay.setVisibility(View.GONE);
        statusBadge.setText("Setup guide (" + (onboardingStep + 1) + "/4)");
        statusBadge.setTextColor(Color.parseColor("#42A5F5"));

        obStepLabel.setText("STOCKPROOF GUIDE / STEP " + (onboardingStep + 1) + " OF " + ONBOARDING_TITLES.length);
        obTitle.setText(ONBOARDING_TITLES[onboardingStep]);
        obBody.setText(ONBOARDING_BODIES[onboardingStep]);
        obBackBtn.setVisibility(onboardingStep == 0 ? View.INVISIBLE : View.VISIBLE);
        obNextBtn.setText(onboardingStep == ONBOARDING_TITLES.length - 1 ? "Start StockProof" : "Next");

        if (onboardingStep == 2) {
            boolean granted = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
            obActionStatus.setVisibility(View.VISIBLE);
            obActionStatus.setText(granted ? "Camera permission: Granted" : "Camera permission: Optional (file picker always works)");
            obActionStatus.setTextColor(Color.parseColor(granted ? "#66BB6A" : "#94A3B8"));
            obActionBtn.setVisibility(View.VISIBLE);
            obActionBtn.setText(granted ? "Camera ready" : "Grant camera access");
            obActionBtn.setEnabled(!granted);
        } else if (onboardingStep == 3) {
            obActionStatus.setVisibility(View.VISIBLE);
            obActionStatus.setText("Checking " + serverUrl + "...");
            obActionStatus.setTextColor(Color.parseColor("#94A3B8"));
            obActionBtn.setVisibility(View.VISIBLE);
            obActionBtn.setText("Check connection");
            obActionBtn.setEnabled(true);
            probeEngineForOnboarding();
        } else {
            obActionStatus.setVisibility(View.GONE);
            obActionBtn.setVisibility(View.GONE);
        }
    }

    private void handleOnboardingAction() {
        if (onboardingStep == 2) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA_PERMISSION);
        } else if (onboardingStep == 3) {
            probeEngineForOnboarding();
        }
    }

    private void probeEngineForOnboarding() {
        final String target = serverUrl;
        ioPool.execute(() -> {
            HttpURLConnection conn = null;
            boolean ok = false;
            String detail = "";
            try {
                conn = (HttpURLConnection) new URL(target + "/api/demo").openConnection();
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(4000);
                conn.setRequestMethod("GET");
                int code = conn.getResponseCode();
                ok = code == 200;
                detail = ok ? "Engine reachable at " + shortHost(target) : "HTTP " + code;
            } catch (Exception exc) {
                detail = "Engine offline at " + shortHost(target) + " (start local server + adb reverse)";
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
            final boolean reachable = ok;
            final String msg = detail;
            runOnUiThread(() -> {
                if (onboardingStep == 3 && onboardingOverlay.getVisibility() == View.VISIBLE) {
                    obActionStatus.setText(msg);
                    obActionStatus.setTextColor(Color.parseColor(reachable ? "#66BB6A" : "#FFA726"));
                }
            });
        });
    }

    private void finishOnboarding() {
        markOnboardingDone();
        onboardingOverlay.setVisibility(View.GONE);
        loadWorkspace();
    }

    private GradientDrawable makeRoundedDrawable(String fillHex, String strokeHex, int radiusDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setShape(GradientDrawable.RECTANGLE);
        gd.setCornerRadius(dp(radiusDp));
        gd.setColor(Color.parseColor(fillHex));
        if (strokeHex != null && !strokeHex.isEmpty()) {
            gd.setStroke(dp(1), Color.parseColor(strokeHex));
        }
        return gd;
    }

    private GradientDrawable makeHeaderGradientDrawable(int topRadiusDp) {
        GradientDrawable gd = new GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                new int[]{Color.parseColor("#1A237E"), Color.parseColor("#0D47A1")});
        float r = dp(topRadiusDp);
        gd.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        return gd;
    }

    private Button makeActionButton(String label, String bgHex, String fgHex, View.OnClickListener listener) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setAllCaps(false);
        btn.setSingleLine(true);
        btn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        btn.setTextColor(Color.parseColor(fgHex));
        btn.setBackground(makeRoundedDrawable(bgHex, "#262D42", 10));
        btn.setPadding(dp(16), dp(10), dp(16), dp(10));
        btn.setOnClickListener(listener);
        return btn;
    }

    private Button makeBarButton(String label, View.OnClickListener listener) {
        Button btn = new Button(this);
        btn.setText(label);
        btn.setAllCaps(false);
        btn.setSingleLine(true);
        btn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        btn.setTextColor(Color.parseColor("#CBD5E1"));
        btn.setBackground(makeRoundedDrawable("#161B2E", "#262D42", 8));
        btn.setMinHeight(dp(30));
        btn.setMinimumHeight(dp(30));
        btn.setMinWidth(0);
        btn.setMinimumWidth(0);
        btn.setPadding(dp(8), dp(3), dp(8), dp(3));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = dp(4);
        btn.setLayoutParams(lp);
        btn.setOnClickListener(listener);
        return btn;
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void configureWebView() {
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);

        webView.addJavascriptInterface(bridge, "StockProofAndroid");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri == null) {
                    return true;
                }
                String target = uri.toString();
                if (isSameOrigin(target, serverUrl)) {
                    return false;
                }
                if ("https".equalsIgnoreCase(uri.getScheme())) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, uri));
                    } catch (Exception ignored) {
                    }
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                mainFrameFailed = false;
                errorOverlay.setVisibility(View.GONE);
                progressBar.setVisibility(View.VISIBLE);
                statusBadge.setText("Loading...");
                statusBadge.setTextColor(Color.parseColor("#94A3B8"));
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                progressBar.setVisibility(View.GONE);
                if (!mainFrameFailed && isSameOrigin(url, serverUrl)) {
                    statusBadge.setText("Connected (" + shortHost(serverUrl) + ")");
                    statusBadge.setTextColor(Color.parseColor("#66BB6A"));
                    view.evaluateJavascript(BLOB_HOOK_JS, null);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    mainFrameFailed = true;
                    String desc = error != null && error.getDescription() != null
                            ? error.getDescription().toString()
                            : "Connection failed";
                    showOfflineOverlay("Could not connect to " + serverUrl + " (" + desc + ").");
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progressBar.setProgress(newProgress);
                progressBar.setVisibility(newProgress >= 100 ? View.GONE : View.VISIBLE);
            }

            @Override
            public boolean onJsAlert(WebView view, String url, String message, JsResult result) {
                if (activeJsDialog != null && activeJsDialog.isShowing()) {
                    activeJsDialog.dismiss();
                }
                activeJsDialog = new AlertDialog.Builder(MainActivity.this)
                        .setTitle("StockProof")
                        .setMessage(message)
                        .setPositiveButton("OK", (d, w) -> result.confirm())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }

            @Override
            public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
                if (activeJsDialog != null && activeJsDialog.isShowing()) {
                    activeJsDialog.dismiss();
                }
                activeJsDialog = new AlertDialog.Builder(MainActivity.this)
                        .setTitle("Confirm action")
                        .setMessage(message)
                        .setPositiveButton("Confirm", (d, w) -> result.confirm())
                        .setNegativeButton("Cancel", (d, w) -> result.cancel())
                        .setOnCancelListener(d -> result.cancel())
                        .show();
                return true;
            }

            @Override
            public boolean onShowFileChooser(
                    WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                pendingCameraUri = null;

                Intent docIntent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                docIntent.addCategory(Intent.CATEGORY_OPENABLE);
                docIntent.setType("*/*");
                if (params != null && params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) {
                    docIntent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                }

                Intent chooser = Intent.createChooser(docIntent, "Select StockProof document");
                boolean allowImage = true;
                if (params != null && params.getAcceptTypes() != null && params.getAcceptTypes().length > 0) {
                    String joined = Arrays.toString(params.getAcceptTypes()).toLowerCase(Locale.US);
                    allowImage = joined.contains("image") || joined.contains(".png") || joined.contains(".jpg") || joined.contains("*/*");
                }
                if (allowImage && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                    Intent camIntent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                    if (camIntent.resolveActivity(getPackageManager()) != null) {
                        String photoName = "scan-" + System.currentTimeMillis() + ".jpg";
                        pendingCameraUri = StockProofFileProvider.uriForCamera(photoName);
                        camIntent.putExtra(MediaStore.EXTRA_OUTPUT, pendingCameraUri);
                        camIntent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camIntent});
                    }
                }
                try {
                    startActivityForResult(chooser, REQ_FILE_CHOOSER);
                } catch (Exception exc) {
                    filePathCallback = null;
                    pendingCameraUri = null;
                    Toast.makeText(MainActivity.this, "No file picker available.", Toast.LENGTH_SHORT).show();
                    return false;
                }
                return true;
            }
        });

        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(
                    String url, String userAgent, String contentDisposition, String mimeType, long contentLength) {
                if (!isSameOrigin(url, serverUrl)) {
                    Toast.makeText(MainActivity.this, "Blocked download from foreign origin.", Toast.LENGTH_SHORT).show();
                    return;
                }
                String fileName = URLUtil.guessFileName(url, contentDisposition, mimeType);
                downloadFromLocalServer(url, fileName);
            }
        });
    }

    private void downloadFromLocalServer(String targetUrl, String fileName) {
        ioPool.execute(() -> {
            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(targetUrl).openConnection();
                conn.setConnectTimeout(10000);
                conn.setReadTimeout(20000);
                conn.setRequestMethod("GET");
                int code = conn.getResponseCode();
                if (code != 200) {
                    throw new IllegalStateException("Server returned HTTP " + code);
                }
                ByteArrayOutputStream baos = new ByteArrayOutputStream();
                try (InputStream in = conn.getInputStream()) {
                    byte[] buf = new byte[8192];
                    int read;
                    int total = 0;
                    while ((read = in.read(buf)) != -1) {
                        total += read;
                        if (total > StockProofBridge.MAX_EXPORT_BYTES) {
                            throw new IllegalStateException("Download exceeds 20 MB limit.");
                        }
                        baos.write(buf, 0, read);
                    }
                }
                File saved = bridge.writeExportBytes(fileName, baos.toByteArray());
                onExportSaved(saved.getName(), baos.size());
            } catch (Exception exc) {
                String msg = exc.getMessage() != null ? exc.getMessage() : "Download failed.";
                runOnUiThread(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show());
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
        });
    }

    private boolean isSameOrigin(String url, String base) {
        if (url == null || base == null) {
            return false;
        }
        try {
            URI u = new URI(url);
            URI b = new URI(base);
            if (u.getScheme() == null || b.getScheme() == null || u.getHost() == null || b.getHost() == null) {
                return false;
            }
            int up = u.getPort() == -1 ? (u.getScheme().equalsIgnoreCase("https") ? 443 : 80) : u.getPort();
            int bp = b.getPort() == -1 ? (b.getScheme().equalsIgnoreCase("https") ? 443 : 80) : b.getPort();
            return u.getScheme().equalsIgnoreCase(b.getScheme())
                    && u.getHost().equalsIgnoreCase(b.getHost())
                    && up == bp;
        } catch (Exception exc) {
            return false;
        }
    }

    private String shortHost(String url) {
        try {
            URI u = new URI(url);
            return u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : "");
        } catch (Exception exc) {
            return url;
        }
    }

    private void loadWorkspace() {
        mainFrameFailed = false;
        errorOverlay.setVisibility(View.GONE);
        onboardingOverlay.setVisibility(View.GONE);
        webView.loadUrl(serverUrl);
    }

    private void showOfflineOverlay(String detail) {
        runOnUiThread(() -> {
            statusBadge.setText("Offline");
            statusBadge.setTextColor(Color.parseColor("#FFA726"));
            errorDetailText.setText(detail + "\nRun StockProof on your workstation with adb reverse tcp:8780 tcp:8780, then tap Retry.");
            errorOverlay.setVisibility(View.VISIBLE);
        });
    }

    private void evalWorkspaceApp(String methodCall) {
        if (webView == null) {
            return;
        }
        if (onboardingOverlay != null && onboardingOverlay.getVisibility() == View.VISIBLE) {
            finishOnboarding();
        }
        String js = "if (window.StockProofApp) { window.StockProofApp." + methodCall + "; }";
        webView.evaluateJavascript(js, null);
    }

    private interface MenuPickCallback {
        void onPick(int index);
    }

    private AlertDialog createDarkShellDialog(View cardView) {
        AlertDialog dlg = new AlertDialog.Builder(this)
                .setView(cardView)
                .create();
        if (dlg.getWindow() != null) {
            dlg.getWindow().setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        }
        return dlg;
    }

    private LinearLayout buildDarkDialogHeader(String titleText, String subtitleText) {
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setBackground(makeHeaderGradientDrawable(15));
        header.setPadding(dp(16), dp(12), dp(16), dp(11));

        TextView titleView = new TextView(this);
        titleView.setText(titleText);
        titleView.setTextColor(Color.parseColor("#FFFFFF"));
        titleView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        titleView.setTypeface(titleView.getTypeface(), android.graphics.Typeface.BOLD);
        header.addView(titleView);

        if (subtitleText != null && !subtitleText.isEmpty()) {
            TextView subView = new TextView(this);
            subView.setText(subtitleText);
            subView.setTextColor(Color.parseColor("#BBDEFB"));
            subView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f);
            subView.setPadding(0, dp(2), 0, 0);
            header.addView(subView);
        }
        return header;
    }

    private void showThemedListDialog(
            String titleText,
            String subtitleText,
            String[] groups,
            String[] items,
            MenuPickCallback callback,
            String neutralLabel,
            Runnable neutralAction) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(makeRoundedDrawable("#111728", "#262D42", 16));

        card.addView(buildDarkDialogHeader(titleText, subtitleText));

        ScrollView scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(true);
        LinearLayout listWrap = new LinearLayout(this);
        listWrap.setOrientation(LinearLayout.VERTICAL);
        listWrap.setPadding(dp(12), dp(8), dp(12), dp(8));

        final AlertDialog[] holder = new AlertDialog[1];
        String prevGroup = "";
        for (int i = 0; i < items.length; i++) {
            final int idx = i;
            String grp = (groups != null && i < groups.length && groups[i] != null) ? groups[i] : "";
            if (!grp.isEmpty() && !grp.equals(prevGroup)) {
                prevGroup = grp;
                TextView grpHeader = new TextView(this);
                grpHeader.setText(grp);
                grpHeader.setTextColor(Color.parseColor("#42A5F5"));
                grpHeader.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10);
                grpHeader.setTypeface(grpHeader.getTypeface(), android.graphics.Typeface.BOLD);
                grpHeader.setPadding(dp(4), i == 0 ? dp(2) : dp(8), dp(4), dp(3));
                listWrap.addView(grpHeader);
            }

            TextView row = new TextView(this);
            row.setText(items[i]);
            row.setTextColor(Color.parseColor("#F1F5F9"));
            row.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
            boolean isAccentRow = items[i].startsWith("AI Assistant") || items[i].startsWith("Section: History");
            row.setBackground(makeRoundedDrawable(
                    isAccentRow ? "#182442" : "#161B2E",
                    isAccentRow ? "#3B82F6" : "#262D42",
                    10));
            row.setPadding(dp(12), dp(8), dp(12), dp(8));
            row.setClickable(true);
            row.setFocusable(true);
            LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            rowLp.bottomMargin = dp(5);
            row.setLayoutParams(rowLp);
            row.setOnClickListener(v -> {
                if (holder[0] != null && holder[0].isShowing()) {
                    holder[0].dismiss();
                }
                if (callback != null) {
                    callback.onPick(idx);
                }
            });
            listWrap.addView(row);
        }
        scroll.addView(listWrap);

        int maxScrollHeight = Math.round(getResources().getDisplayMetrics().heightPixels * 0.66f);
        LinearLayout.LayoutParams scrollLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        scroll.setLayoutParams(scrollLp);
        card.addView(scroll);
        scroll.post(() -> {
            if (scroll.getHeight() > maxScrollHeight) {
                ViewGroup.LayoutParams lp = scroll.getLayoutParams();
                lp.height = maxScrollHeight;
                scroll.setLayoutParams(lp);
            }
        });

        LinearLayout footer = new LinearLayout(this);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        footer.setPadding(dp(12), dp(6), dp(12), dp(12));

        if (neutralLabel != null && neutralAction != null) {
            Button nBtn = makeActionButton(neutralLabel, "#161B2E", "#90CAF9", v -> {
                if (holder[0] != null && holder[0].isShowing()) {
                    holder[0].dismiss();
                }
                neutralAction.run();
            });
            nBtn.setPadding(dp(14), dp(7), dp(14), dp(7));
            LinearLayout.LayoutParams nlp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            nlp.rightMargin = dp(8);
            nBtn.setLayoutParams(nlp);
            footer.addView(nBtn);
        }

        Button closeBtn = makeActionButton("Close", "#1D233A", "#E2E8F0", v -> {
            if (holder[0] != null && holder[0].isShowing()) {
                holder[0].dismiss();
            }
        });
        closeBtn.setPadding(dp(16), dp(7), dp(16), dp(7));
        footer.addView(closeBtn);
        card.addView(footer);

        holder[0] = createDarkShellDialog(card);
        holder[0].show();
    }

    private void showAppMenuDialog() {
        final String[] items = {
                "Section: Overview (All modules)",
                "Section: Claim pack",
                "Section: Saved vault and shares",
                "Section: Stock ledger and cover",
                "Section: Scans and AI center",
                "Section: History and RAG archive",
                "Section: Privacy and DPDP center",
                "AI Assistant (Voice and Chat)",
                "Language (13 Indian languages)",
                "Workspace options and preferences",
                "Emergency: Revoke all surveyor links",
                "Run SQLite Vault SHA-256 audit",
                "Probe configured AI providers",
                "Print current packet",
                "Server connection URL",
                "Reload workspace"
        };
        final String[] groups = {
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "WORKSPACE SECTIONS",
                "AI, VOICE & PREFERENCES",
                "AI, VOICE & PREFERENCES",
                "AI, VOICE & PREFERENCES",
                "VAULT & SYSTEM TOOLS",
                "VAULT & SYSTEM TOOLS",
                "VAULT & SYSTEM TOOLS",
                "VAULT & SYSTEM TOOLS",
                "VAULT & SYSTEM TOOLS",
                "VAULT & SYSTEM TOOLS"
        };
        showThemedListDialog(
                "StockProof menu",
                "Navigate modules, voice AI, 13 languages, and vault security",
                groups,
                items,
                which -> {
                    switch (which) {
                        case 0:
                            evalWorkspaceApp("setView('all')");
                            break;
                        case 1:
                            evalWorkspaceApp("setView('claim')");
                            break;
                        case 2:
                            evalWorkspaceApp("setView('vault')");
                            break;
                        case 3:
                            evalWorkspaceApp("setView('ledger')");
                            break;
                        case 4:
                            evalWorkspaceApp("setView('scans')");
                            break;
                        case 5:
                            evalWorkspaceApp("setView('history')");
                            break;
                        case 6:
                            evalWorkspaceApp("setView('privacy')");
                            break;
                        case 7:
                            evalWorkspaceApp("openChat({})");
                            break;
                        case 8:
                            showLanguageDialog();
                            break;
                        case 9:
                            evalWorkspaceApp("openOptions()");
                            break;
                        case 10:
                            evalWorkspaceApp("revokeAllShares()");
                            break;
                        case 11:
                            evalWorkspaceApp("runAudit()");
                            break;
                        case 12:
                            evalWorkspaceApp("probeAi()");
                            break;
                        case 13:
                            requestPrint();
                            break;
                        case 14:
                            showServerDialog();
                            break;
                        case 15:
                            loadWorkspace();
                            break;
                        default:
                            break;
                    }
                },
                null,
                null);
    }

    private void showLanguageDialog() {
        String[] labels = new String[INDIAN_LANGUAGES.length];
        for (int i = 0; i < INDIAN_LANGUAGES.length; i++) {
            labels[i] = INDIAN_LANGUAGES[i][1] + " (" + INDIAN_LANGUAGES[i][0] + ")";
        }
        showThemedListDialog(
                "Select workspace and voice language",
                "Translates UI controls, Mic speech recognition, and Speaker audio",
                null,
                labels,
                which -> {
                    if (which >= 0 && which < INDIAN_LANGUAGES.length) {
                        String code = INDIAN_LANGUAGES[which][0];
                        evalWorkspaceApp("setLanguage('" + code + "')");
                    }
                },
                null,
                null);
    }

    private void showServerDialog() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(makeRoundedDrawable("#111728", "#262D42", 16));
        card.addView(buildDarkDialogHeader(
                "StockProof server URL",
                "Use http://127.0.0.1:8780 (via adb reverse) or an https:// host."));

        LinearLayout body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(16), dp(14), dp(16), dp(10));

        EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setText(serverUrl);
        input.setTextColor(Color.parseColor("#F1F5F9"));
        input.setHintTextColor(Color.parseColor("#64748B"));
        input.setBackground(makeRoundedDrawable("#0A0E1A", "#262D42", 8));
        input.setSelection(serverUrl.length());
        input.setPadding(dp(12), dp(10), dp(12), dp(10));
        body.addView(input);
        card.addView(body);

        final AlertDialog[] holder = new AlertDialog[1];
        LinearLayout footer = new LinearLayout(this);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        footer.setPadding(dp(12), dp(6), dp(12), dp(14));

        Button resetBtn = makeActionButton("Reset default", "#161B2E", "#90CAF9", v -> {
            if (holder[0] != null) holder[0].dismiss();
            serverUrl = DEFAULT_SERVER_URL;
            getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                    .edit()
                    .putString(KEY_SERVER_URL, serverUrl)
                    .apply();
            loadWorkspace();
        });
        resetBtn.setPadding(dp(12), dp(8), dp(12), dp(8));

        Button cancelBtn = makeActionButton("Cancel", "#1D233A", "#CBD5E1", v -> {
            if (holder[0] != null) holder[0].dismiss();
        });
        cancelBtn.setPadding(dp(12), dp(8), dp(12), dp(8));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clp.leftMargin = dp(8);
        clp.rightMargin = dp(8);
        cancelBtn.setLayoutParams(clp);

        Button connectBtn = makeActionButton("Connect", "#42A5F5", "#0A0E1A", v -> {
            String candidate = input.getText().toString().trim();
            if (!isSafeServerUrl(candidate)) {
                Toast.makeText(this, "Invalid URL. Only loopback http:// or https:// is allowed.", Toast.LENGTH_LONG).show();
                return;
            }
            if (holder[0] != null) holder[0].dismiss();
            serverUrl = candidate;
            getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                    .edit()
                    .putString(KEY_SERVER_URL, serverUrl)
                    .apply();
            loadWorkspace();
        });
        connectBtn.setPadding(dp(14), dp(8), dp(14), dp(8));

        footer.addView(resetBtn);
        footer.addView(cancelBtn);
        footer.addView(connectBtn);
        card.addView(footer);

        holder[0] = createDarkShellDialog(card);
        holder[0].show();
    }

    private void showExportsDialog() {
        File dir = bridge.getExportsDir();
        File[] files = dir.listFiles();
        List<File> saved = new ArrayList<>();
        if (files != null) {
            Arrays.sort(files, Comparator.comparingLong(File::lastModified).reversed());
            for (File f : files) {
                if (f.isFile() && !f.getName().startsWith(".")) {
                    saved.add(f);
                }
            }
        }
        if (saved.isEmpty()) {
            showThemedListDialog(
                    "Saved exports",
                    "No exported files yet. Export JSON, CSV, HTML packet, or ZIP bundle from the workspace.",
                    null,
                    new String[]{},
                    null,
                    null,
                    null);
            return;
        }
        String[] labels = new String[saved.size()];
        for (int i = 0; i < saved.size(); i++) {
            File f = saved.get(i);
            labels[i] = f.getName() + " (" + f.length() + " bytes)";
        }
        showThemedListDialog(
                "Saved exports (" + saved.size() + ")",
                "Tap any verified export on this device to share or delete",
                null,
                labels,
                idx -> showSingleExportActions(saved.get(idx)),
                "Print page",
                this::requestPrint);
    }

    private void showSingleExportActions(File file) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(makeRoundedDrawable("#111728", "#262D42", 16));
        card.addView(buildDarkDialogHeader(file.getName(), "Size: " + file.length() + " bytes"));

        final AlertDialog[] holder = new AlertDialog[1];
        LinearLayout footer = new LinearLayout(this);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        footer.setPadding(dp(12), dp(14), dp(12), dp(14));

        Button delBtn = makeActionButton("Delete", "#2A151B", "#EF9A9A", v -> {
            if (holder[0] != null) holder[0].dismiss();
            if (file.delete()) {
                Toast.makeText(this, "Deleted " + file.getName(), Toast.LENGTH_SHORT).show();
            }
        });
        delBtn.setPadding(dp(14), dp(8), dp(14), dp(8));

        Button cancelBtn = makeActionButton("Cancel", "#1D233A", "#CBD5E1", v -> {
            if (holder[0] != null) holder[0].dismiss();
        });
        cancelBtn.setPadding(dp(14), dp(8), dp(14), dp(8));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clp.leftMargin = dp(8);
        clp.rightMargin = dp(8);
        cancelBtn.setLayoutParams(clp);

        Button shareBtn = makeActionButton("Share file", "#42A5F5", "#0A0E1A", v -> {
            if (holder[0] != null) holder[0].dismiss();
            shareExportFile(file);
        });
        shareBtn.setPadding(dp(14), dp(8), dp(14), dp(8));

        footer.addView(delBtn);
        footer.addView(cancelBtn);
        footer.addView(shareBtn);
        card.addView(footer);

        holder[0] = createDarkShellDialog(card);
        holder[0].show();
    }

    private void shareExportFile(File file) {
        try {
            Uri uri = StockProofFileProvider.uriForExport(file.getName());
            Intent share = new Intent(Intent.ACTION_SEND);
            share.setType(getContentResolver().getType(uri));
            share.putExtra(Intent.EXTRA_STREAM, uri);
            share.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(share, "Share " + file.getName()));
        } catch (Exception exc) {
            Toast.makeText(this, "Could not open share sheet.", Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_CAMERA_SCAN) {
            SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
            File captured = pendingScanFile;
            String target = pendingScanTarget;
            if (captured == null) {
                String savedPath = prefs.getString(KEY_PENDING_SCAN_PATH, null);
                if (savedPath != null) {
                    captured = new File(savedPath);
                }
                target = prefs.getString(KEY_PENDING_SCAN_TARGET, "claim");
            }
            pendingScanFile = null;
            prefs.edit().remove(KEY_PENDING_SCAN_PATH).remove(KEY_PENDING_SCAN_TARGET).apply();

            if (resultCode == RESULT_OK) {
                if (data != null && data.getStringExtra(CameraScanActivity.EXTRA_OUTPUT_PATH) != null) {
                    File scanned = new File(data.getStringExtra(CameraScanActivity.EXTRA_OUTPUT_PATH));
                    if (scanned.isFile() && scanned.length() > 0) {
                        deliverCapturedScan(scanned, target);
                        return;
                    }
                }
                if (captured != null && captured.isFile() && captured.length() > 0) {
                    deliverCapturedScan(captured, target);
                    return;
                }
                // Fallback if OEM camera returned an inline bitmap or URI instead of writing EXTRA_OUTPUT
                if (data != null && data.getData() != null) {
                    deliverCapturedUri(data.getData(), target);
                    return;
                }
                if (data != null && data.getExtras() != null && data.getExtras().get("data") instanceof Bitmap) {
                    deliverCapturedBitmap((Bitmap) data.getExtras().get("data"), target);
                    return;
                }
                Toast.makeText(this, "Camera returned an empty photo. Please retry.", Toast.LENGTH_LONG).show();
            } else if (captured != null && captured.exists()) {
                captured.delete();
            }
            return;
        }
        if (requestCode == REQ_VOICE_INPUT) {
            if (resultCode == RESULT_OK && data != null) {
                ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
                if (matches != null && !matches.isEmpty() && matches.get(0) != null && !matches.get(0).trim().isEmpty()) {
                    deliverVoiceResultToWebView(matches.get(0).trim(), "");
                } else {
                    deliverVoiceResultToWebView("", "No speech detected. Speak again or tap a quick-fetch chip.");
                }
            } else {
                deliverVoiceResultToWebView("", "");
            }
            return;
        }
        if (requestCode == REQ_FILE_CHOOSER) {
            if (filePathCallback == null) {
                return;
            }
            Uri[] results = null;
            if (resultCode == RESULT_OK) {
                if (data != null && data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                    ClipData clip = data.getClipData();
                    results = new Uri[clip.getItemCount()];
                    for (int i = 0; i < clip.getItemCount(); i++) {
                        results[i] = clip.getItemAt(i).getUri();
                    }
                } else if (data != null && data.getData() != null) {
                    results = new Uri[]{data.getData()};
                } else if (pendingCameraUri != null) {
                    results = new Uri[]{pendingCameraUri};
                }
            }
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
            pendingCameraUri = null;
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode == REQ_CAMERA_SCAN_PERMISSION) {
            boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            if (granted) {
                launchCameraScanIntent(pendingScanTarget);
            } else {
                Toast.makeText(this, "Camera permission is required to scan invoices.", Toast.LENGTH_LONG).show();
            }
            return;
        }
        if (requestCode == REQ_VOICE_PERMISSION) {
            boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            if (granted) {
                launchVoiceRecognizerIntent(pendingVoiceLang);
            } else {
                deliverVoiceResultToWebView("", "Microphone permission is required for voice queries, or tap any quick-fetch chip.");
            }
            return;
        }
        if (requestCode == REQ_CAMERA_PERMISSION) {
            boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            Toast.makeText(this, granted ? "Camera permission granted." : "Camera permission denied.", Toast.LENGTH_SHORT).show();
            if (onboardingOverlay.getVisibility() == View.VISIBLE && onboardingStep == 2) {
                showOnboarding(2);
            }
            return;
        }
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
    }

    @Override
    public void onBackPressed() {
        if (onboardingOverlay != null && onboardingOverlay.getVisibility() == View.VISIBLE) {
            if (onboardingStep > 0) {
                showOnboarding(onboardingStep - 1);
            } else {
                finishOnboarding();
            }
            return;
        }
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (ttsEngine != null) {
            try {
                ttsEngine.stop();
                ttsEngine.shutdown();
            } catch (Exception ignored) {
            }
            ttsEngine = null;
            ttsReady = false;
        }
        ioPool.shutdownNow();
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }

    @Override
    public String getServerUrl() {
        return serverUrl;
    }

    @Override
    public void onExportSaved(String fileName, int byteCount) {
        runOnUiThread(() -> Toast.makeText(
                MainActivity.this,
                "Saved " + fileName + " (" + byteCount + " bytes)",
                Toast.LENGTH_SHORT).show());
    }

    @Override
    public void requestPrint() {
        runOnUiThread(() -> {
            PrintManager pm = (PrintManager) getSystemService(Context.PRINT_SERVICE);
            if (pm != null && webView != null) {
                PrintDocumentAdapter adapter = webView.createPrintDocumentAdapter("StockProof-Packet");
                pm.print("StockProof Evidence Packet", adapter, new PrintAttributes.Builder().build());
            }
        });
    }

    private void restoreConnectedBadge() {
        if (statusBadge == null) {
            return;
        }
        if (!mainFrameFailed && serverUrl != null) {
            statusBadge.setText("Connected (" + shortHost(serverUrl) + ")");
            statusBadge.setTextColor(Color.parseColor("#66BB6A"));
        } else {
            statusBadge.setText("Ready");
            statusBadge.setTextColor(Color.parseColor("#94A3B8"));
        }
    }

    @Override
    public void onOperationProgress(int percent, String stage, String state) {
        runOnUiThread(() -> {
            if (activeJsDialog != null && activeJsDialog.isShowing()) {
                try {
                    activeJsDialog.dismiss();
                } catch (Exception ignored) {
                }
                activeJsDialog = null;
            }
            if (progressBar == null || statusBadge == null) {
                return;
            }
            final int epoch = ++progressEpoch;
            int pct = Math.max(0, Math.min(100, percent));
            String st = state != null ? state : "running";
            String label = (stage != null && !stage.trim().isEmpty()) ? stage.trim() : "Working...";
            if ("idle".equals(st)) {
                progressBar.setVisibility(View.GONE);
                restoreConnectedBadge();
                return;
            }
            progressBar.setVisibility(View.VISIBLE);
            progressBar.setProgress(pct);
            int tintColor = Color.parseColor("#42A5F5");
            if ("ok".equals(st)) {
                tintColor = Color.parseColor("#66BB6A");
                statusBadge.setTextColor(tintColor);
                statusBadge.setText(label);
                progressBar.postDelayed(() -> {
                    if (epoch == progressEpoch) {
                        progressBar.setVisibility(View.GONE);
                        restoreConnectedBadge();
                    }
                }, 2200);
            } else if ("warn".equals(st)) {
                tintColor = Color.parseColor("#FFA726");
                statusBadge.setTextColor(tintColor);
                statusBadge.setText(label);
                progressBar.postDelayed(() -> {
                    if (epoch == progressEpoch) {
                        progressBar.setVisibility(View.GONE);
                        restoreConnectedBadge();
                    }
                }, 2500);
            } else if ("error".equals(st)) {
                tintColor = Color.parseColor("#EF5350");
                statusBadge.setTextColor(tintColor);
                statusBadge.setText("Error: " + label);
                Toast.makeText(MainActivity.this, label, Toast.LENGTH_LONG).show();
            } else {
                statusBadge.setTextColor(Color.parseColor("#90CAF9"));
                statusBadge.setText(pct + "% - " + label);
            }
            if (Build.VERSION.SDK_INT >= 21) {
                progressBar.setProgressTintList(android.content.res.ColorStateList.valueOf(tintColor));
            }
        });
    }

    @Override
    public void requestCameraScan(String target) {
        runOnUiThread(() -> {
            pendingScanTarget = (target != null && !target.trim().isEmpty()) ? target.trim() : "claim";
            if (onboardingOverlay != null && onboardingOverlay.getVisibility() == View.VISIBLE) {
                finishOnboarding();
            }
            if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA_SCAN_PERMISSION);
                return;
            }
            launchCameraScanIntent(pendingScanTarget);
        });
    }

    @Override
    public void requestVoiceInput(String langCode) {
        runOnUiThread(() -> {
            pendingVoiceLang = (langCode != null && !langCode.trim().isEmpty()) ? langCode.trim() : "en-IN";
            if (onboardingOverlay != null && onboardingOverlay.getVisibility() == View.VISIBLE) {
                finishOnboarding();
            }
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_VOICE_PERMISSION);
                return;
            }
            launchVoiceRecognizerIntent(pendingVoiceLang);
        });
    }

    private void launchVoiceRecognizerIntent(String langCode) {
        try {
            if (ttsEngine != null) {
                try {
                    ttsEngine.stop();
                } catch (Exception ignored) {
                }
            }
            Intent speech = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            speech.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            speech.putExtra(RecognizerIntent.EXTRA_LANGUAGE, langCode);
            speech.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, langCode);
            speech.putExtra(RecognizerIntent.EXTRA_ONLY_RETURN_LANGUAGE_PREFERENCE, langCode);
            speech.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3);
            speech.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak your StockProof question (" + langCode + ")");
            startActivityForResult(speech, REQ_VOICE_INPUT);
        } catch (Exception exc) {
            deliverVoiceResultToWebView("", "Android voice recognizer is unavailable on this device. Tap any quick-fetch chip instead.");
        }
    }

    private void deliverVoiceResultToWebView(String transcript, String errorMsg) {
        runOnUiThread(() -> {
            if (webView != null) {
                String js = "if (typeof window.__spOnVoiceResult === 'function') {"
                        + "window.__spOnVoiceResult("
                        + org.json.JSONObject.quote(transcript != null ? transcript : "") + ","
                        + org.json.JSONObject.quote(errorMsg != null ? errorMsg : "") + ");"
                        + "}";
                webView.evaluateJavascript(js, null);
            }
        });
    }

    private void notifyTtsDone() {
        runOnUiThread(() -> {
            if (webView != null) {
                webView.evaluateJavascript("if (typeof window.__spOnTtsDone === 'function') { window.__spOnTtsDone(); }", null);
            }
        });
    }

    private void speakWithReadyTts(String clean, String langCode) {
        if (ttsEngine == null || !ttsReady) {
            notifyTtsDone();
            return;
        }
        try {
            String safeLang = (langCode != null && !langCode.trim().isEmpty()) ? langCode.trim() : "en-IN";
            Locale target = Locale.forLanguageTag(safeLang);
            int avail = ttsEngine.setLanguage(target);
            if (avail == TextToSpeech.LANG_MISSING_DATA || avail == TextToSpeech.LANG_NOT_SUPPORTED) {
                ttsEngine.setLanguage(Locale.forLanguageTag("en-IN"));
            }
            ttsEngine.setSpeechRate(0.98f);
            int res = ttsEngine.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "sp_utt_" + System.currentTimeMillis());
            if (res == TextToSpeech.ERROR) {
                notifyTtsDone();
            }
        } catch (Exception exc) {
            notifyTtsDone();
        }
    }

    @Override
    public void requestSpeakText(String text, String langCode) {
        runOnUiThread(() -> {
            if (text == null || text.trim().isEmpty()) {
                notifyTtsDone();
                return;
            }
            String clean = text.trim();
            if (clean.length() > 3200) {
                clean = clean.substring(0, 3200);
            }
            String safeLang = (langCode != null && !langCode.trim().isEmpty()) ? langCode.trim() : "en-IN";
            if (ttsEngine == null) {
                pendingTtsText = clean;
                pendingTtsLang = safeLang;
                ttsEngine = new TextToSpeech(getApplicationContext(), status -> runOnUiThread(() -> {
                    if (ttsEngine == null) {
                        return;
                    }
                    if (status == TextToSpeech.SUCCESS) {
                        ttsReady = true;
                        ttsEngine.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                            @Override
                            public void onStart(String utteranceId) {
                            }

                            @Override
                            public void onDone(String utteranceId) {
                                notifyTtsDone();
                            }

                            @Override
                            public void onError(String utteranceId) {
                                notifyTtsDone();
                            }
                        });
                        if (pendingTtsText != null) {
                            String queuedText = pendingTtsText;
                            String queuedLang = pendingTtsLang;
                            pendingTtsText = null;
                            speakWithReadyTts(queuedText, queuedLang);
                        }
                    } else {
                        ttsReady = false;
                        pendingTtsText = null;
                        notifyTtsDone();
                    }
                }));
                return;
            }
            if (!ttsReady) {
                pendingTtsText = clean;
                pendingTtsLang = safeLang;
                return;
            }
            speakWithReadyTts(clean, safeLang);
        });
    }

    @Override
    public void requestStopSpeaking() {
        runOnUiThread(() -> {
            pendingTtsText = null;
            if (ttsEngine != null) {
                try {
                    ttsEngine.stop();
                } catch (Exception ignored) {
                }
            }
            notifyTtsDone();
        });
    }

    private void launchCameraScanIntent(String target) {
        try {
            pendingScanTarget = target;
            pendingScanFile = null;
            getSharedPreferences(PREFS_NAME, MODE_PRIVATE)
                    .edit()
                    .putString(KEY_PENDING_SCAN_TARGET, target)
                    .remove(KEY_PENDING_SCAN_PATH)
                    .apply();
            Intent intent = new Intent(this, CameraScanActivity.class);
            startActivityForResult(intent, REQ_CAMERA_SCAN);
        } catch (Exception exc) {
            pendingScanFile = null;
            Toast.makeText(this, "Could not launch StockProof scanner.", Toast.LENGTH_LONG).show();
        }
    }

    private void deliverCapturedUri(Uri uri, String target) {
        Toast.makeText(this, "Processing scanned invoice...", Toast.LENGTH_SHORT).show();
        ioPool.execute(() -> {
            try {
                Bitmap bmp;
                if (Build.VERSION.SDK_INT >= 28) {
                    ImageDecoder.Source src = ImageDecoder.createSource(getContentResolver(), uri);
                    bmp = ImageDecoder.decodeBitmap(src, (decoder, info, s) -> {
                        decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                        int maxDim = Math.max(info.getSize().getWidth(), info.getSize().getHeight());
                        if (maxDim > MAX_SCAN_EDGE_PX) {
                            float ratio = MAX_SCAN_EDGE_PX / (float) maxDim;
                            decoder.setTargetSize(
                                    Math.max(1, Math.round(info.getSize().getWidth() * ratio)),
                                    Math.max(1, Math.round(info.getSize().getHeight() * ratio)));
                        }
                    });
                } else {
                    try (InputStream in = getContentResolver().openInputStream(uri)) {
                        bmp = BitmapFactory.decodeStream(in);
                    }
                }
                if (bmp == null) {
                    throw new IllegalStateException("Could not decode camera image.");
                }
                byte[] jpegBytes = encodeCrispJpeg(bmp);
                bmp.recycle();
                pushScanToWebView("scan-" + System.currentTimeMillis() + ".jpg", jpegBytes, target);
            } catch (Exception exc) {
                String msg = exc.getMessage() != null ? exc.getMessage() : "Could not process scanned photo.";
                runOnUiThread(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_LONG).show());
            }
        });
    }

    private void deliverCapturedBitmap(Bitmap bmp, String target) {
        ioPool.execute(() -> {
            try {
                byte[] jpegBytes = encodeCrispJpeg(bmp);
                pushScanToWebView("scan-" + System.currentTimeMillis() + ".jpg", jpegBytes, target);
            } catch (Exception exc) {
                String msg = exc.getMessage() != null ? exc.getMessage() : "Could not process scanned photo.";
                runOnUiThread(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_LONG).show());
            }
        });
    }

    private void deliverCapturedScan(File captured, String target) {
        onOperationProgress(10, "Preparing camera photo...", "running");
        ioPool.execute(() -> {
            try {
                byte[] jpegBytes = compressAndOrientScan(captured);
                onOperationProgress(18, "Sending scan to OCR & LLM...", "running");
                pushScanToWebView(captured.getName(), jpegBytes, target);
            } catch (Exception exc) {
                String msg = exc.getMessage() != null ? exc.getMessage() : "Could not process scanned photo.";
                onOperationProgress(15, msg, "error");
            } finally {
                captured.delete();
            }
        });
    }

    private void pushScanToWebView(String name, byte[] jpegBytes, String target) {
        final String b64 = Base64.encodeToString(jpegBytes, Base64.NO_WRAP);
        final String safeTarget = "ledger".equals(target) ? "ledger" : "claim";
        runOnUiThread(() -> {
            if (webView != null) {
                String js = "if (typeof window.__spOnCameraScan === 'function') {"
                        + "window.__spOnCameraScan(" + org.json.JSONObject.quote(name) + ","
                        + org.json.JSONObject.quote(b64) + ","
                        + org.json.JSONObject.quote(safeTarget) + ");"
                        + "}";
                webView.evaluateJavascript(js, null);
            }
        });
    }

    private byte[] encodeCrispJpeg(Bitmap bmp) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int quality = 92;
        bmp.compress(Bitmap.CompressFormat.JPEG, quality, out);
        while (out.size() > 5 * 1024 * 1024 && quality > 65) {
            out.reset();
            quality -= 8;
            bmp.compress(Bitmap.CompressFormat.JPEG, quality, out);
        }
        return out.toByteArray();
    }

    private byte[] compressAndOrientScan(File file) throws Exception {
        if (Build.VERSION.SDK_INT >= 28) {
            ImageDecoder.Source src = ImageDecoder.createSource(file);
            Bitmap bmp = ImageDecoder.decodeBitmap(src, (decoder, info, s) -> {
                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                int maxDim = Math.max(info.getSize().getWidth(), info.getSize().getHeight());
                if (maxDim > MAX_SCAN_EDGE_PX) {
                    float ratio = MAX_SCAN_EDGE_PX / (float) maxDim;
                    decoder.setTargetSize(
                            Math.max(1, Math.round(info.getSize().getWidth() * ratio)),
                            Math.max(1, Math.round(info.getSize().getHeight() * ratio)));
                }
            });
            try {
                return encodeCrispJpeg(bmp);
            } finally {
                bmp.recycle();
            }
        }
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(file.getAbsolutePath(), bounds);
        int longest = Math.max(bounds.outWidth, bounds.outHeight);
        int sample = 1;
        while (longest / (sample * 2) >= MAX_SCAN_EDGE_PX) {
            sample *= 2;
        }
        BitmapFactory.Options opts = new BitmapFactory.Options();
        opts.inSampleSize = sample;
        Bitmap bmp = BitmapFactory.decodeFile(file.getAbsolutePath(), opts);
        if (bmp == null) {
            throw new IllegalStateException("Could not decode camera photo.");
        }
        try {
            int rotation = 0;
            try {
                ExifInterface exif = new ExifInterface(file.getAbsolutePath());
                int orient = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
                if (orient == ExifInterface.ORIENTATION_ROTATE_90) rotation = 90;
                else if (orient == ExifInterface.ORIENTATION_ROTATE_180) rotation = 180;
                else if (orient == ExifInterface.ORIENTATION_ROTATE_270) rotation = 270;
            } catch (Exception ignored) {
            }
            int curMax = Math.max(bmp.getWidth(), bmp.getHeight());
            float scale = curMax > MAX_SCAN_EDGE_PX ? (MAX_SCAN_EDGE_PX / (float) curMax) : 1.0f;
            if (rotation != 0 || scale < 1.0f) {
                Matrix m = new Matrix();
                if (scale < 1.0f) m.postScale(scale, scale);
                if (rotation != 0) m.postRotate(rotation);
                Bitmap transformed = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
                if (transformed != bmp) {
                    bmp.recycle();
                    bmp = transformed;
                }
            }
            return encodeCrispJpeg(bmp);
        } finally {
            bmp.recycle();
        }
    }
}
