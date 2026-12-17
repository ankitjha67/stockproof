package com.stockproof.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.ImageFormat;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CameraMetadata;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.CaptureResult;
import android.hardware.camera2.TotalCaptureResult;
import android.hardware.camera2.params.MeteringRectangle;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.ExifInterface;
import android.media.Image;
import android.media.ImageReader;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Size;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Collections;

/**
 * Native Camera2 document scanner with hardware OIS/EIS stabilization, continuous & tap-to-focus AF,
 * torch control, document alignment guide, on-device sharpness check, rotate and contrast enhancement.
 */
public class CameraScanActivity extends Activity {
    public static final String EXTRA_OUTPUT_PATH = "output_path";
    private static final int MAX_EDGE_PX = 2400;

    private TextureView textureView;
    private OverlayView overlayView;
    private TextView hudText;
    private Button torchBtn;
    private Button captureBtn;

    private LinearLayout previewBar;
    private FrameLayout reviewLayer;
    private ImageView reviewImage;
    private TextView reviewInfoText;
    private Button enhanceBtn;

    private CameraManager cameraManager;
    private String cameraId;
    private CameraCharacteristics characteristics;
    private CameraDevice cameraDevice;
    private CameraCaptureSession captureSession;
    private CaptureRequest.Builder previewBuilder;
    private ImageReader imageReader;
    private HandlerThread bgThread;
    private Handler bgHandler;

    private boolean torchOn = false;
    private boolean oisSupported = false;
    private boolean eisSupported = false;
    private boolean hasFlash = false;
    private int sensorOrientation = 90;
    private boolean capturing = false;

    private Bitmap rawBitmap;
    private Bitmap displayBitmap;
    private boolean enhanceEnabled = true;
    private int extraRotationDeg = 0;

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            Toast.makeText(this, "Camera permission is required.", Toast.LENGTH_SHORT).show();
            setResult(RESULT_CANCELED);
            finish();
            return;
        }
        setContentView(buildUi());
    }

    private View buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        root.setFitsSystemWindows(true);

        textureView = new TextureView(this);
        root.addView(textureView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        overlayView = new OverlayView(this);
        root.addView(overlayView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        textureView.setOnTouchListener((v, ev) -> {
            if (ev.getAction() == MotionEvent.ACTION_UP && !capturing) {
                triggerTapFocus(ev.getX(), ev.getY());
            }
            return true;
        });

        // Top HUD bar
        LinearLayout topHud = new LinearLayout(this);
        topHud.setOrientation(LinearLayout.HORIZONTAL);
        topHud.setGravity(Gravity.CENTER_VERTICAL);
        topHud.setBackgroundColor(Color.parseColor("#CC0A0E1A"));
        topHud.setPadding(dp(12), dp(10), dp(12), dp(10));

        hudText = new TextView(this);
        hudText.setText("Align invoice inside frame / Tap to focus");
        hudText.setTextColor(Color.parseColor("#E2E8F0"));
        hudText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        hudText.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        torchBtn = makeBtn("Torch: OFF", "#1E293B", "#E2E8F0", v -> toggleTorch());
        Button closeBtn = makeBtn("Close", "#1E293B", "#CBD5E1", v -> {
            setResult(RESULT_CANCELED);
            finish();
        });
        LinearLayout.LayoutParams cLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cLp.leftMargin = dp(6);
        closeBtn.setLayoutParams(cLp);

        topHud.addView(hudText);
        topHud.addView(torchBtn);
        topHud.addView(closeBtn);
        root.addView(topHud, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP));

        // Bottom shutter bar
        previewBar = new LinearLayout(this);
        previewBar.setOrientation(LinearLayout.HORIZONTAL);
        previewBar.setGravity(Gravity.CENTER);
        previewBar.setBackgroundColor(Color.parseColor("#CC0A0E1A"));
        previewBar.setPadding(dp(16), dp(14), dp(16), dp(18));

        captureBtn = makeBtn("Capture crisp scan", "#42A5F5", "#0A0E1A", v -> triggerLockedCapture());
        captureBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        captureBtn.setPadding(dp(26), dp(12), dp(26), dp(12));
        previewBar.addView(captureBtn);
        root.addView(previewBar, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));

        // Post-capture review layer (sharpness check + enhance + rotate + retake/use)
        reviewLayer = new FrameLayout(this);
        reviewLayer.setBackgroundColor(Color.parseColor("#0A0E1A"));
        reviewLayer.setVisibility(View.GONE);

        LinearLayout revCol = new LinearLayout(this);
        revCol.setOrientation(LinearLayout.VERTICAL);

        reviewInfoText = new TextView(this);
        reviewInfoText.setBackgroundColor(Color.parseColor("#111728"));
        reviewInfoText.setTextColor(Color.parseColor("#E2E8F0"));
        reviewInfoText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        reviewInfoText.setPadding(dp(14), dp(12), dp(14), dp(12));
        revCol.addView(reviewInfoText, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        reviewImage = new ImageView(this);
        reviewImage.setScaleType(ImageView.ScaleType.FIT_CENTER);
        reviewImage.setBackgroundColor(Color.BLACK);
        revCol.addView(reviewImage, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        LinearLayout revControls = new LinearLayout(this);
        revControls.setOrientation(LinearLayout.HORIZONTAL);
        revControls.setGravity(Gravity.CENTER);
        revControls.setBackgroundColor(Color.parseColor("#111728"));
        revControls.setPadding(dp(10), dp(12), dp(10), dp(16));

        Button retakeBtn = makeBtn("Retake", "#1E293B", "#E2E8F0", v -> returnToCamera());
        Button rotateBtn = makeBtn("Rotate 90", "#1E293B", "#E2E8F0", v -> {
            extraRotationDeg = (extraRotationDeg + 90) % 360;
            refreshReviewBitmap();
        });
        enhanceBtn = makeBtn("Enhance: ON", "#1E293B", "#66BB6A", v -> {
            enhanceEnabled = !enhanceEnabled;
            enhanceBtn.setText(enhanceEnabled ? "Enhance: ON" : "Enhance: OFF");
            enhanceBtn.setTextColor(Color.parseColor(enhanceEnabled ? "#66BB6A" : "#CBD5E1"));
            refreshReviewBitmap();
        });
        Button useBtn = makeBtn("Use scan", "#42A5F5", "#0A0E1A", v -> saveAndFinish());

        for (Button b : new Button[]{retakeBtn, rotateBtn, enhanceBtn, useBtn}) {
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.leftMargin = dp(4);
            lp.rightMargin = dp(4);
            b.setLayoutParams(lp);
            revControls.addView(b);
        }
        revCol.addView(revControls, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        reviewLayer.addView(revCol, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(reviewLayer, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        return root;
    }

    private Button makeBtn(String text, String bgHex, String fgHex, View.OnClickListener listener) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setSingleLine(true);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        b.setTextColor(Color.parseColor(fgHex));
        b.setBackgroundColor(Color.parseColor(bgHex));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(dp(36));
        b.setMinimumHeight(dp(36));
        b.setPadding(dp(11), dp(6), dp(11), dp(6));
        b.setOnClickListener(listener);
        return b;
    }

    @Override
    protected void onResume() {
        super.onResume();
        startBgThread();
        if (textureView.isAvailable()) {
            openCamera();
        } else {
            textureView.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
                @Override
                public void onSurfaceTextureAvailable(SurfaceTexture surface, int width, int height) {
                    openCamera();
                }
                @Override public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {}
                @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture surface) { return true; }
                @Override public void onSurfaceTextureUpdated(SurfaceTexture surface) {}
            });
        }
    }

    @Override
    protected void onPause() {
        closeCamera();
        stopBgThread();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        recycleBitmaps();
        super.onDestroy();
    }

    private void recycleBitmaps() {
        if (displayBitmap != null && displayBitmap != rawBitmap) {
            displayBitmap.recycle();
        }
        displayBitmap = null;
        if (rawBitmap != null) {
            rawBitmap.recycle();
            rawBitmap = null;
        }
    }

    private void startBgThread() {
        bgThread = new HandlerThread("StockProofCamera2");
        bgThread.start();
        bgHandler = new Handler(bgThread.getLooper());
    }

    private void stopBgThread() {
        if (bgThread != null) {
            bgThread.quitSafely();
            try {
                bgThread.join(1000);
            } catch (InterruptedException ignored) {
            }
            bgThread = null;
            bgHandler = null;
        }
    }

    @SuppressLint("MissingPermission")
    private void openCamera() {
        try {
            cameraManager = (CameraManager) getSystemService(Context.CAMERA_SERVICE);
            if (cameraManager == null) {
                throw new IllegalStateException("Camera service unavailable.");
            }
            cameraId = null;
            for (String id : cameraManager.getCameraIdList()) {
                CameraCharacteristics cc = cameraManager.getCameraCharacteristics(id);
                Integer facing = cc.get(CameraCharacteristics.LENS_FACING);
                if (facing != null && facing == CameraCharacteristics.LENS_FACING_BACK) {
                    cameraId = id;
                    characteristics = cc;
                    break;
                }
            }
            if (cameraId == null) {
                String[] ids = cameraManager.getCameraIdList();
                if (ids.length == 0) throw new IllegalStateException("No camera found.");
                cameraId = ids[0];
                characteristics = cameraManager.getCameraCharacteristics(cameraId);
            }

            Integer orient = characteristics.get(CameraCharacteristics.SENSOR_ORIENTATION);
            sensorOrientation = orient != null ? orient : 90;
            Boolean flashAvail = characteristics.get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
            hasFlash = flashAvail != null && flashAvail;
            oisSupported = containsMode(
                    characteristics.get(CameraCharacteristics.LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION),
                    CameraMetadata.LENS_OPTICAL_STABILIZATION_MODE_ON);
            eisSupported = containsMode(
                    characteristics.get(CameraCharacteristics.CONTROL_AVAILABLE_VIDEO_STABILIZATION_MODES),
                    CameraMetadata.CONTROL_VIDEO_STABILIZATION_MODE_ON);

            StreamConfigurationMap map = characteristics.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
            Size captureSize = chooseCaptureSize(map != null ? map.getOutputSizes(ImageFormat.JPEG) : null);
            imageReader = ImageReader.newInstance(captureSize.getWidth(), captureSize.getHeight(), ImageFormat.JPEG, 2);
            imageReader.setOnImageAvailableListener(reader -> {
                Image img = reader.acquireLatestImage();
                if (img == null) return;
                try {
                    ByteBuffer buf = img.getPlanes()[0].getBuffer();
                    byte[] bytes = new byte[buf.remaining()];
                    buf.get(bytes);
                    onJpegCaptured(bytes);
                } finally {
                    img.close();
                }
            }, bgHandler);

            runOnUiThread(() -> {
                torchBtn.setVisibility(hasFlash ? View.VISIBLE : View.GONE);
                String stab = oisSupported ? "OIS ON" : (eisSupported ? "EIS ON" : "AF ON");
                hudText.setText(stab + " / Tap invoice to focus");
            });

            cameraManager.openCamera(cameraId, new CameraDevice.StateCallback() {
                @Override
                public void onOpened(CameraDevice camera) {
                    cameraDevice = camera;
                    startPreviewSession();
                }
                @Override
                public void onDisconnected(CameraDevice camera) {
                    camera.close();
                    cameraDevice = null;
                }
                @Override
                public void onError(CameraDevice camera, int error) {
                    camera.close();
                    cameraDevice = null;
                    runOnUiThread(() -> {
                        Toast.makeText(CameraScanActivity.this, "Camera error (" + error + ").", Toast.LENGTH_SHORT).show();
                        setResult(RESULT_CANCELED);
                        finish();
                    });
                }
            }, bgHandler);
        } catch (Exception exc) {
            Toast.makeText(this, "Could not open camera: " + exc.getMessage(), Toast.LENGTH_LONG).show();
            setResult(RESULT_CANCELED);
            finish();
        }
    }

    private boolean containsMode(int[] modes, int target) {
        if (modes == null) return false;
        for (int m : modes) {
            if (m == target) return true;
        }
        return false;
    }

    private Size chooseCaptureSize(Size[] sizes) {
        if (sizes == null || sizes.length == 0) return new Size(1920, 1440);
        Size best = sizes[0];
        int bestScore = Integer.MAX_VALUE;
        for (Size s : sizes) {
            int maxEdge = Math.max(s.getWidth(), s.getHeight());
            int minEdge = Math.min(s.getWidth(), s.getHeight());
            if (maxEdge >= 1600 && maxEdge <= 4200 && minEdge >= 1000) {
                int diff = Math.abs(maxEdge - 2400);
                if (diff < bestScore) {
                    bestScore = diff;
                    best = s;
                }
            }
        }
        return best;
    }

    private void applyStabilizationAndQuality(CaptureRequest.Builder builder) {
        builder.set(CaptureRequest.CONTROL_MODE, CameraMetadata.CONTROL_MODE_AUTO);
        builder.set(CaptureRequest.CONTROL_AF_MODE, CameraMetadata.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
        builder.set(CaptureRequest.CONTROL_AE_MODE, CameraMetadata.CONTROL_AE_MODE_ON);
        builder.set(CaptureRequest.CONTROL_AWB_MODE, CameraMetadata.CONTROL_AWB_MODE_AUTO);
        if (oisSupported) {
            builder.set(CaptureRequest.LENS_OPTICAL_STABILIZATION_MODE, CameraMetadata.LENS_OPTICAL_STABILIZATION_MODE_ON);
        } else if (eisSupported) {
            builder.set(CaptureRequest.CONTROL_VIDEO_STABILIZATION_MODE, CameraMetadata.CONTROL_VIDEO_STABILIZATION_MODE_ON);
        }
        if (hasFlash) {
            builder.set(CaptureRequest.FLASH_MODE,
                    torchOn ? CameraMetadata.FLASH_MODE_TORCH : CameraMetadata.FLASH_MODE_OFF);
        }
    }

    private void startPreviewSession() {
        if (cameraDevice == null || !textureView.isAvailable()) return;
        try {
            SurfaceTexture st = textureView.getSurfaceTexture();
            st.setDefaultBufferSize(1920, 1080);
            Surface previewSurface = new Surface(st);
            previewBuilder = cameraDevice.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            previewBuilder.addTarget(previewSurface);
            applyStabilizationAndQuality(previewBuilder);

            cameraDevice.createCaptureSession(
                    Arrays.asList(previewSurface, imageReader.getSurface()),
                    new CameraCaptureSession.StateCallback() {
                        @Override
                        public void onConfigured(CameraCaptureSession session) {
                            if (cameraDevice == null) return;
                            captureSession = session;
                            try {
                                captureSession.setRepeatingRequest(previewBuilder.build(), null, bgHandler);
                            } catch (Exception ignored) {
                            }
                        }
                        @Override
                        public void onConfigureFailed(CameraCaptureSession session) {
                            runOnUiThread(() -> Toast.makeText(CameraScanActivity.this, "Camera preview failed.", Toast.LENGTH_SHORT).show());
                        }
                    }, bgHandler);
        } catch (Exception ignored) {
        }
    }

    private void toggleTorch() {
        if (!hasFlash || captureSession == null || previewBuilder == null) return;
        torchOn = !torchOn;
        torchBtn.setText(torchOn ? "Torch: ON" : "Torch: OFF");
        torchBtn.setTextColor(Color.parseColor(torchOn ? "#FFA726" : "#E2E8F0"));
        try {
            previewBuilder.set(CaptureRequest.FLASH_MODE,
                    torchOn ? CameraMetadata.FLASH_MODE_TORCH : CameraMetadata.FLASH_MODE_OFF);
            captureSession.setRepeatingRequest(previewBuilder.build(), null, bgHandler);
        } catch (Exception ignored) {
        }
    }

    private void triggerTapFocus(float x, float y) {
        overlayView.showFocusRing(x, y);
        if (captureSession == null || previewBuilder == null || characteristics == null) return;
        try {
            Rect sensorRect = characteristics.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE);
            if (sensorRect == null) return;
            float nx = Math.max(0f, Math.min(1f, y / Math.max(1, textureView.getHeight())));
            float ny = Math.max(0f, Math.min(1f, 1f - x / Math.max(1, textureView.getWidth())));
            int cx = (int) (nx * sensorRect.width());
            int cy = (int) (ny * sensorRect.height());
            int half = Math.min(sensorRect.width(), sensorRect.height()) / 10;
            Rect focusRect = new Rect(
                    Math.max(0, cx - half), Math.max(0, cy - half),
                    Math.min(sensorRect.width(), cx + half), Math.min(sensorRect.height(), cy + half));
            MeteringRectangle region = new MeteringRectangle(focusRect, MeteringRectangle.METERING_WEIGHT_MAX - 1);
            Integer maxAf = characteristics.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AF);
            if (maxAf != null && maxAf > 0) {
                previewBuilder.set(CaptureRequest.CONTROL_AF_REGIONS, new MeteringRectangle[]{region});
            }
            Integer maxAe = characteristics.get(CameraCharacteristics.CONTROL_MAX_REGIONS_AE);
            if (maxAe != null && maxAe > 0) {
                previewBuilder.set(CaptureRequest.CONTROL_AE_REGIONS, new MeteringRectangle[]{region});
            }
            previewBuilder.set(CaptureRequest.CONTROL_AF_MODE, CameraMetadata.CONTROL_AF_MODE_AUTO);
            previewBuilder.set(CaptureRequest.CONTROL_AF_TRIGGER, CameraMetadata.CONTROL_AF_TRIGGER_START);
            captureSession.capture(previewBuilder.build(), null, bgHandler);
            previewBuilder.set(CaptureRequest.CONTROL_AF_TRIGGER, CameraMetadata.CONTROL_AF_TRIGGER_IDLE);
            previewBuilder.set(CaptureRequest.CONTROL_AF_MODE, CameraMetadata.CONTROL_AF_MODE_CONTINUOUS_PICTURE);
            captureSession.setRepeatingRequest(previewBuilder.build(), null, bgHandler);
        } catch (Exception ignored) {
        }
    }

    private void triggerLockedCapture() {
        if (capturing || cameraDevice == null || captureSession == null) return;
        capturing = true;
        captureBtn.setEnabled(false);
        captureBtn.setText("Focusing...");
        try {
            // Lock autofocus briefly before taking the still shot for maximum text sharpness
            previewBuilder.set(CaptureRequest.CONTROL_AF_TRIGGER, CameraMetadata.CONTROL_AF_TRIGGER_START);
            captureSession.capture(previewBuilder.build(), new CameraCaptureSession.CaptureCallback() {
                private boolean fired = false;
                private void shootIfReady(CaptureResult result) {
                    if (fired) return;
                    Integer afState = result.get(CaptureResult.CONTROL_AF_STATE);
                    if (afState == null
                            || afState == CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED
                            || afState == CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED
                            || afState == CaptureResult.CONTROL_AF_STATE_PASSIVE_FOCUSED) {
                        fired = true;
                        captureStillPicture();
                    }
                }
                @Override
                public void onCaptureProgressed(CameraCaptureSession s, CaptureRequest r, CaptureResult p) {
                    shootIfReady(p);
                }
                @Override
                public void onCaptureCompleted(CameraCaptureSession s, CaptureRequest r, TotalCaptureResult res) {
                    if (!fired) {
                        fired = true;
                        captureStillPicture();
                    }
                }
            }, bgHandler);
        } catch (Exception exc) {
            captureStillPicture();
        }
    }

    private void captureStillPicture() {
        if (cameraDevice == null || captureSession == null) return;
        try {
            CaptureRequest.Builder still = cameraDevice.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE);
            still.addTarget(imageReader.getSurface());
            applyStabilizationAndQuality(still);
            still.set(CaptureRequest.EDGE_MODE, CameraMetadata.EDGE_MODE_HIGH_QUALITY);
            still.set(CaptureRequest.NOISE_REDUCTION_MODE, CameraMetadata.NOISE_REDUCTION_MODE_HIGH_QUALITY);
            still.set(CaptureRequest.JPEG_QUALITY, (byte) 95);
            still.set(CaptureRequest.JPEG_ORIENTATION, sensorOrientation);
            captureSession.capture(still.build(), null, bgHandler);
        } catch (Exception exc) {
            capturing = false;
            runOnUiThread(() -> {
                captureBtn.setEnabled(true);
                captureBtn.setText("Capture crisp scan");
                Toast.makeText(CameraScanActivity.this, "Capture failed. Retry.", Toast.LENGTH_SHORT).show();
            });
        }
    }

    private void onJpegCaptured(byte[] jpegBytes) {
        try {
            int rot = 0;
            try {
                ExifInterface exif = new ExifInterface(new ByteArrayInputStream(jpegBytes));
                int orient = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
                if (orient == ExifInterface.ORIENTATION_ROTATE_90) rot = 90;
                else if (orient == ExifInterface.ORIENTATION_ROTATE_180) rot = 180;
                else if (orient == ExifInterface.ORIENTATION_ROTATE_270) rot = 270;
            } catch (Exception ignored) {
            }
            Bitmap decoded = BitmapFactory.decodeByteArray(jpegBytes, 0, jpegBytes.length);
            if (decoded == null) {
                throw new IllegalStateException("Camera returned undecodable JPEG.");
            }
            int maxEdge = Math.max(decoded.getWidth(), decoded.getHeight());
            float scale = maxEdge > MAX_EDGE_PX ? (MAX_EDGE_PX / (float) maxEdge) : 1.0f;
            if (rot != 0 || scale < 1.0f) {
                Matrix m = new Matrix();
                if (scale < 1.0f) m.postScale(scale, scale);
                if (rot != 0) m.postRotate(rot);
                Bitmap next = Bitmap.createBitmap(decoded, 0, 0, decoded.getWidth(), decoded.getHeight(), m, true);
                if (next != decoded) {
                    decoded.recycle();
                    decoded = next;
                }
            }
            final Bitmap finalBmp = decoded;
            runOnUiThread(() -> {
                recycleBitmaps();
                rawBitmap = finalBmp;
                extraRotationDeg = 0;
                enhanceEnabled = true;
                enhanceBtn.setText("Enhance: ON");
                enhanceBtn.setTextColor(Color.parseColor("#66BB6A"));
                refreshReviewBitmap();
                reviewLayer.setVisibility(View.VISIBLE);
                capturing = false;
                captureBtn.setEnabled(true);
                captureBtn.setText("Capture crisp scan");
            });
        } catch (Exception exc) {
            capturing = false;
            runOnUiThread(() -> {
                captureBtn.setEnabled(true);
                captureBtn.setText("Capture crisp scan");
                Toast.makeText(CameraScanActivity.this, "Scan decode error. Please retake.", Toast.LENGTH_LONG).show();
            });
        }
    }

    private void refreshReviewBitmap() {
        if (rawBitmap == null) return;
        Bitmap working = rawBitmap;
        if (extraRotationDeg != 0) {
            Matrix m = new Matrix();
            m.postRotate(extraRotationDeg);
            working = Bitmap.createBitmap(rawBitmap, 0, 0, rawBitmap.getWidth(), rawBitmap.getHeight(), m, true);
        }
        if (enhanceEnabled) {
            Bitmap enhanced = applyDocumentContrast(working);
            if (working != rawBitmap) working.recycle();
            working = enhanced;
        }
        if (displayBitmap != null && displayBitmap != rawBitmap) {
            displayBitmap.recycle();
        }
        displayBitmap = working;
        reviewImage.setImageBitmap(displayBitmap);

        double sharpness = computeSharpnessScore(displayBitmap);
        String verdict = sharpness >= 120.0 ? "Sharpness: Crisp (ready for OCR)"
                : (sharpness >= 55.0 ? "Sharpness: Acceptable (check small digits)"
                : "Sharpness: Low / Blurry (tap Retake and hold steady)");
        reviewInfoText.setText(verdict + " / " + displayBitmap.getWidth() + "x" + displayBitmap.getHeight() + " px");
        reviewInfoText.setTextColor(Color.parseColor(sharpness >= 55.0 ? "#66BB6A" : "#FFA726"));
    }

    private Bitmap applyDocumentContrast(Bitmap src) {
        Bitmap out = Bitmap.createBitmap(src.getWidth(), src.getHeight(), Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(out);
        Paint p = new Paint(Paint.FILTER_BITMAP_FLAG);
        // Mild contrast boost (1.22x) + slight shadow lift for crisp OCR text without clipping
        float contrast = 1.22f;
        float translate = (-0.5f * contrast + 0.5f) * 255f + 6f;
        ColorMatrix cm = new ColorMatrix(new float[]{
                contrast, 0, 0, 0, translate,
                0, contrast, 0, 0, translate,
                0, 0, contrast, 0, translate,
                0, 0, 0, 1, 0
        });
        p.setColorFilter(new ColorMatrixColorFilter(cm));
        c.drawBitmap(src, 0, 0, p);
        return out;
    }

    private double computeSharpnessScore(Bitmap bmp) {
        // Fast center-crop Laplacian variance on a 320px thumbnail
        int w = 320;
        int h = Math.max(64, Math.round(bmp.getHeight() * (320f / Math.max(1, bmp.getWidth()))));
        Bitmap small = Bitmap.createScaledBitmap(bmp, w, h, true);
        int[] px = new int[w * h];
        small.getPixels(px, 0, w, 0, 0, w, h);
        small.recycle();
        int[] gray = new int[w * h];
        for (int i = 0; i < px.length; i++) {
            int c = px[i];
            gray[i] = (((c >> 16) & 0xFF) * 77 + ((c >> 8) & 0xFF) * 150 + (c & 0xFF) * 29) >> 8;
        }
        double sum = 0;
        double sumSq = 0;
        int count = 0;
        for (int y = h / 6; y < (h * 5) / 6; y++) {
            int row = y * w;
            for (int x = w / 6; x < (w * 5) / 6; x++) {
                int idx = row + x;
                int lap = -4 * gray[idx] + gray[idx - 1] + gray[idx + 1] + gray[idx - w] + gray[idx + w];
                sum += lap;
                sumSq += (double) lap * lap;
                count++;
            }
        }
        if (count == 0) return 0;
        double mean = sum / count;
        return Math.max(0, (sumSq / count) - (mean * mean));
    }

    private void returnToCamera() {
        reviewLayer.setVisibility(View.GONE);
        recycleBitmaps();
    }

    private void saveAndFinish() {
        if (displayBitmap == null) return;
        try {
            File dir = new File(getCacheDir(), "camera");
            if (!dir.exists()) dir.mkdirs();
            File outFile = new File(dir, "scan-" + System.currentTimeMillis() + ".jpg");
            try (FileOutputStream fos = new FileOutputStream(outFile)) {
                displayBitmap.compress(Bitmap.CompressFormat.JPEG, 92, fos);
                fos.flush();
            }
            Intent res = new Intent();
            res.putExtra(EXTRA_OUTPUT_PATH, outFile.getAbsolutePath());
            setResult(RESULT_OK, res);
            finish();
        } catch (Exception exc) {
            Toast.makeText(this, "Could not save scan: " + exc.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void closeCamera() {
        if (captureSession != null) {
            captureSession.close();
            captureSession = null;
        }
        if (cameraDevice != null) {
            cameraDevice.close();
            cameraDevice = null;
        }
        if (imageReader != null) {
            imageReader.close();
            imageReader = null;
        }
    }

    private static class OverlayView extends View {
        private final Paint framePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint ringPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private float focusX = -1;
        private float focusY = -1;
        private long focusUntil = 0;

        OverlayView(Context ctx) {
            super(ctx);
            framePaint.setColor(Color.parseColor("#B042A5F5"));
            framePaint.setStyle(Paint.Style.STROKE);
            framePaint.setStrokeWidth(5f);
            ringPaint.setColor(Color.parseColor("#FF66BB6A"));
            ringPaint.setStyle(Paint.Style.STROKE);
            ringPaint.setStrokeWidth(4f);
        }

        void showFocusRing(float x, float y) {
            focusX = x;
            focusY = y;
            focusUntil = System.currentTimeMillis() + 900;
            invalidate();
            postDelayed(this::invalidate, 950);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            int w = getWidth();
            int h = getHeight();
            float padX = w * 0.08f;
            float padTop = h * 0.14f;
            float padBot = h * 0.16f;
            float corner = 44f;
            float left = padX;
            float top = padTop;
            float right = w - padX;
            float bottom = h - padBot;

            // Draw four crisp document alignment corner brackets
            canvas.drawLine(left, top, left + corner, top, framePaint);
            canvas.drawLine(left, top, left, top + corner, framePaint);
            canvas.drawLine(right - corner, top, right, top, framePaint);
            canvas.drawLine(right, top, right, top + corner, framePaint);
            canvas.drawLine(left, bottom - corner, left, bottom, framePaint);
            canvas.drawLine(left, bottom, left + corner, bottom, framePaint);
            canvas.drawLine(right - corner, bottom, right, bottom, framePaint);
            canvas.drawLine(right, bottom - corner, right, bottom, framePaint);

            if (focusX >= 0 && System.currentTimeMillis() < focusUntil) {
                canvas.drawCircle(focusX, focusY, 48f, ringPaint);
            }
        }
    }
}
