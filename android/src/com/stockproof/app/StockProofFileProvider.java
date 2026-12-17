package com.stockproof.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.Locale;

/**
 * Minimal read/write ContentProvider scoped strictly to app-private exports and camera cache.
 * Avoids external AndroidX dependencies while supporting Android 14 scoped URI sharing and camera capture.
 */
public class StockProofFileProvider extends ContentProvider {
    public static final String AUTHORITY = "com.stockproof.app.files";

    public static Uri uriForExport(String fileName) {
        return new Uri.Builder()
                .scheme("content")
                .authority(AUTHORITY)
                .appendPath("exports")
                .appendPath(StockProofBridge.sanitizeFileName(fileName))
                .build();
    }

    public static Uri uriForCamera(String fileName) {
        return new Uri.Builder()
                .scheme("content")
                .authority(AUTHORITY)
                .appendPath("camera")
                .appendPath(StockProofBridge.sanitizeFileName(fileName))
                .build();
    }

    private File resolveSafeFile(Uri uri) throws FileNotFoundException {
        Context ctx = getContext();
        if (ctx == null || uri == null) {
            throw new FileNotFoundException("Provider context unavailable.");
        }
        java.util.List<String> segments = uri.getPathSegments();
        if (segments == null || segments.size() != 2) {
            throw new FileNotFoundException("Invalid file URI.");
        }
        String bucket = segments.get(0);
        String name = StockProofBridge.sanitizeFileName(segments.get(1));
        File baseDir;
        if ("exports".equals(bucket)) {
            baseDir = ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            if (baseDir == null) {
                baseDir = new File(ctx.getFilesDir(), "exports");
            }
        } else if ("camera".equals(bucket)) {
            baseDir = new File(ctx.getCacheDir(), "camera");
        } else {
            throw new FileNotFoundException("Unsupported URI bucket.");
        }
        if (!baseDir.exists()) {
            baseDir.mkdirs();
        }
        File target = new File(baseDir, name);
        try {
            File canonicalBase = baseDir.getCanonicalFile();
            File canonicalTarget = target.getCanonicalFile();
            if (!canonicalTarget.getPath().startsWith(canonicalBase.getPath() + File.separator)) {
                throw new FileNotFoundException("Path traversal rejected.");
            }
            return canonicalTarget;
        } catch (IOException exc) {
            throw new FileNotFoundException("Could not resolve file path.");
        }
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        String path = uri != null ? uri.getLastPathSegment() : "";
        String lower = path != null ? path.toLowerCase(Locale.US) : "";
        if (lower.endsWith(".json")) return "application/json";
        if (lower.endsWith(".csv")) return "text/csv";
        if (lower.endsWith(".html")) return "text/html";
        if (lower.endsWith(".zip")) return "application/zip";
        if (lower.endsWith(".pdf")) return "application/pdf";
        if (lower.endsWith(".png")) return "image/png";
        if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
        return "application/octet-stream";
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File file = resolveSafeFile(uri);
        int pfdMode = ParcelFileDescriptor.parseMode(mode != null ? mode : "r");
        return ParcelFileDescriptor.open(file, pfdMode);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        try {
            File file = resolveSafeFile(uri);
            String[] cols = projection != null ? projection
                    : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
            MatrixCursor cursor = new MatrixCursor(cols, 1);
            Object[] values = new Object[cols.length];
            for (int i = 0; i < cols.length; i++) {
                if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) {
                    values[i] = file.getName();
                } else if (OpenableColumns.SIZE.equals(cols[i])) {
                    values[i] = file.length();
                }
            }
            cursor.addRow(values);
            return cursor;
        } catch (FileNotFoundException exc) {
            return new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, 0);
        }
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("Insert not supported.");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Delete not supported.");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Update not supported.");
    }
}
