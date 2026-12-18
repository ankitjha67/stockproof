package com.stockproof.app;

import android.content.Context;
import android.os.Build;
import android.os.Environment;
import android.util.Base64;
import android.webkit.JavascriptInterface;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.Arrays;
import java.util.Comparator;

public class StockProofBridge {
    public static final int MAX_EXPORT_BYTES = 20 * 1024 * 1024;

    public interface Host {
        String getServerUrl();
        void onExportSaved(String fileName, int byteCount);
        void requestPrint();
        void requestCameraScan(String target);
        void onOperationProgress(int percent, String stage, String state);
        void requestVoiceInput(String langCode);
        void requestSpeakText(String text, String langCode);
        void requestStopSpeaking();
    }

    private final Context context;
    private final Host host;

    public StockProofBridge(Context context, Host host) {
        this.context = context.getApplicationContext();
        this.host = host;
    }

    public static String sanitizeFileName(String raw) {
        if (raw == null) {
            return "stockproof-export.bin";
        }
        String trimmed = raw.trim();
        int slash = Math.max(trimmed.lastIndexOf('/'), trimmed.lastIndexOf('\\'));
        if (slash >= 0) {
            trimmed = trimmed.substring(slash + 1);
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < trimmed.length() && sb.length() < 120; i++) {
            char ch = trimmed.charAt(i);
            int type = Character.getType(ch);
            if (ch < 32 || type == Character.CONTROL || type == Character.FORMAT) {
                continue;
            }
            if (ch == '"' || ch == ';' || ch == ':' || ch == '*' || ch == '?' || ch == '<' || ch == '>' || ch == '|') {
                sb.append('_');
            } else {
                sb.append(ch);
            }
        }
        String clean = sb.toString().trim();
        if (clean.isEmpty() || clean.equals(".") || clean.equals("..")) {
            return "stockproof-export.bin";
        }
        return clean;
    }

    public File getExportsDir() {
        File dir = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        if (dir == null) {
            dir = new File(context.getFilesDir(), "exports");
        }
        if (!dir.exists()) {
            dir.mkdirs();
        }
        return dir;
    }

    public File writeExportBytes(String fileName, byte[] data) throws IOException {
        if (data == null || data.length == 0) {
            throw new IOException("Export payload is empty.");
        }
        if (data.length > MAX_EXPORT_BYTES) {
            throw new IOException("Export exceeds the 20 MB limit.");
        }
        String safeName = sanitizeFileName(fileName);
        File dir = getExportsDir();
        File target = new File(dir, safeName);
        File canonicalDir = dir.getCanonicalFile();
        File canonicalTarget = target.getCanonicalFile();
        if (!canonicalTarget.getPath().startsWith(canonicalDir.getPath() + File.separator)) {
            throw new IOException("Unsafe export path.");
        }
        File temp = new File(dir, "." + safeName + ".tmp");
        try (FileOutputStream fos = new FileOutputStream(temp)) {
            fos.write(data);
            fos.flush();
        }
        if (target.exists() && !target.delete()) {
            temp.delete();
            throw new IOException("Could not replace existing export file.");
        }
        if (!temp.renameTo(target)) {
            temp.delete();
            throw new IOException("Could not finalize export file.");
        }
        return target;
    }

    @JavascriptInterface
    public String saveExport(String fileName, String mimeType, String base64Content) {
        JSONObject result = new JSONObject();
        try {
            if (base64Content == null || base64Content.isEmpty()) {
                throw new IllegalArgumentException("Missing export data.");
            }
            if (base64Content.length() > (MAX_EXPORT_BYTES * 4 / 3) + 16) {
                throw new IllegalArgumentException("Export exceeds the 20 MB limit.");
            }
            byte[] decoded = Base64.decode(base64Content, Base64.DEFAULT);
            File saved = writeExportBytes(fileName, decoded);
            host.onExportSaved(saved.getName(), decoded.length);
            result.put("ok", true);
            result.put("name", saved.getName());
            result.put("path", saved.getAbsolutePath());
            result.put("bytes", decoded.length);
        } catch (Exception exc) {
            try {
                result.put("ok", false);
                result.put("error", exc.getMessage() != null ? exc.getMessage() : "Could not save export.");
            } catch (Exception ignored) {
            }
        }
        return result.toString();
    }

    @JavascriptInterface
    public String listExports() {
        JSONArray arr = new JSONArray();
        File dir = getExportsDir();
        File[] files = dir.listFiles();
        if (files != null) {
            Arrays.sort(files, Comparator.comparingLong(File::lastModified).reversed());
            for (File f : files) {
                if (!f.isFile() || f.getName().startsWith(".")) {
                    continue;
                }
                try {
                    JSONObject item = new JSONObject();
                    item.put("name", f.getName());
                    item.put("bytes", f.length());
                    item.put("modified", f.lastModified());
                    arr.put(item);
                } catch (Exception ignored) {
                }
            }
        }
        return arr.toString();
    }

    @JavascriptInterface
    public String getAppInfo() {
        JSONObject info = new JSONObject();
        try {
            info.put("app", "StockProof Android");
            info.put("version", "2.7.0");
            info.put("sdk", Build.VERSION.SDK_INT);
            info.put("model", Build.MODEL);
            info.put("server_url", host.getServerUrl());
            info.put("voice_tts", true);
            info.put("voice_stt", true);
            info.put("languages", 13);
        } catch (Exception ignored) {
        }
        return info.toString();
    }

    @JavascriptInterface
    public void printCurrentPage() {
        host.requestPrint();
    }

    @JavascriptInterface
    public void openCameraScan(String target) {
        host.requestCameraScan(target != null ? target : "claim");
    }

    @JavascriptInterface
    public void reportProgress(int percent, String stage, String state) {
        host.onOperationProgress(percent, stage != null ? stage : "", state != null ? state : "running");
    }

    @JavascriptInterface
    public void startVoiceInput(String langCode) {
        host.requestVoiceInput(langCode != null ? langCode : "en-IN");
    }

    @JavascriptInterface
    public void speakText(String text, String langCode) {
        host.requestSpeakText(text != null ? text : "", langCode != null ? langCode : "en-IN");
    }

    @JavascriptInterface
    public void stopSpeaking() {
        host.requestStopSpeaking();
    }
}
