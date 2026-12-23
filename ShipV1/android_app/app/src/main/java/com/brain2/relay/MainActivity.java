package com.brain2.relay;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Date;
import java.util.Deque;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Brain2 Minimalist 1-Screen Companion App:
 * 1. Wi-Fi HTTP receiver (port 8080) that the ESP32-S3 pendant uploads 60 s
 *    WAV chunks to. The pendant bakes the real wall-clock epoch into each
 *    filename, so the app trusts it over any estimate.
 * 2. Queues chunks locally (pending_chunks/) and forwards them over
 *    HTTPS/Cloudflare to the Brain2 PC Server (/api/v1/ingest-chunk).
 * 3. Displays live receiver state so the relay is observable: every upload,
 *    every failure and every sync is appended to an on-screen event log.
 *
 * BLE is no longer used (raw 48 kHz stereo needs ~192 KB/s, far beyond BLE
 * throughput). BlePendantClient is kept only as a reference implementation.
 */
public class MainActivity extends Activity implements PendantReceiverServer.Listener, BlePendantClient.Listener {
    private static final int PICK_WAV_REQUEST = 1001;
    private static final int PENDANT_PORT = 8080;
    private static final int LOG_LINES = 12;

    private final Handler uiHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newCachedThreadPool();
    private final Deque<String> logLines = new ArrayDeque<>();

    private SharedPreferences prefs;
    private File queueDir;
    private PendantReceiverServer pendantServer;
    private BlePendantClient bleClient;
    private ServerApiClient apiClient;
    private MediaPlayer mediaPlayer;
    private WifiManager.WifiLock wifiLock;
    private PowerManager.WakeLock wakeLock;

    private EditText serverUrlInput;
    private CheckBox paidCheckBox;
    private TextView receiverStatusView;
    private TextView lastChunkView;
    private TextView receiverLogView;
    private TextView queueStatusView;
    private TextView serverStatusView;
    private LinearLayout reviewListContainer;
    private String lastChunkText = "Last chunk: none yet";

    private TextView pendantLogView;
    private TextView pendantHealthView;
    private TextView researchPathView;
    private File lastEnrollWavFile;
    private final List<String> pendantLogLines = new ArrayList<>();

    @Override
    public void onPendantLog(String message) {
        String ts = new SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(new Date());
        uiHandler.post(() -> {
            pendantLogLines.add(0, ts + "  " + message);
            while (pendantLogLines.size() > 15) {
                pendantLogLines.remove(pendantLogLines.size() - 1);
            }
            if (pendantLogView != null) {
                pendantLogView.setText(String.join("\n", pendantLogLines));
            }
        });
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        prefs = getSharedPreferences("brain2_relay_prefs", MODE_PRIVATE);
        String savedUrl = prefs.getString("server_url", "https://brain2.mind2.xyz");
        // Migrate stale URLs (old quick tunnels, localhost, 127.0.0.1) to the
        // permanent named tunnel so the app never gets stuck pointing at a dead
        // or local-only address.
        if (savedUrl.contains("trycloudflare.com")
                || savedUrl.contains("127.0.0.1")
                || savedUrl.contains("localhost")) {
            savedUrl = "https://brain2.mind2.xyz";
            prefs.edit().putString("server_url", savedUrl).apply();
        }
        apiClient = new ServerApiClient(savedUrl);

        queueDir = new File(getFilesDir(), "pending_chunks");
        if (!queueDir.exists()) {
            queueDir.mkdirs();
        }

        setContentView(buildMinimalistUi(savedUrl));

        acquireRelayLocks();

        pendantServer = new PendantReceiverServer(PENDANT_PORT, queueDir, this);
        if (prefs.getBoolean("research_enabled", false)) {
            pendantServer.setResearchState(true, prefs.getString("research_subject", "sub_01"), "test");
        }
        pendantServer.start();
        startPendantHealthTicker();

        String ip = PendantReceiverServer.getLocalIpAddress();
        receiverStatusView.setText("Receiver: starting on port " + PENDANT_PORT + " ...");
        appendLog("phone ip " + ip + ", port " + PENDANT_PORT);
        appendLog("waiting for pendant on http://" + ip + ":" + PENDANT_PORT);

        updateLocalQueueBadge();
        refreshAll();
        if (pendantServer.countPendingWavs() > 0) {
            scheduleAutoSync();
        }
    }

    /**
     * Without a wake lock + high-performance Wi-Fi lock Android suspends the
     * socket once the screen turns off. The pendant then connects, sends a few
     * KB, and stalls with no error on either side.
     */
    private void acquireRelayLocks() {
        try {
            PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
            if (pm != null) {
                wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "brain2:relay");
                wakeLock.setReferenceCounted(false);
                wakeLock.acquire();
            }
        } catch (Exception e) {
            appendLog("wake lock failed: " + e.getMessage());
        }
        try {
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
            if (wm != null) {
                wifiLock = wm.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "brain2:relay");
                wifiLock.setReferenceCounted(false);
                wifiLock.acquire();
            }
        } catch (Exception e) {
            appendLog("wifi lock failed: " + e.getMessage());
        }
    }

    private void releaseRelayLocks() {
        try {
            if (wifiLock != null && wifiLock.isHeld()) wifiLock.release();
        } catch (Exception ignored) {
        }
        try {
            if (wakeLock != null && wakeLock.isHeld()) wakeLock.release();
        } catch (Exception ignored) {
        }
        wifiLock = null;
        wakeLock = null;
    }

    /** Append one line to the on-screen event log (bounded, most recent last). */
    private void appendLog(String message) {
        String stamp = new SimpleDateFormat("HH:mm:ss", Locale.US).format(new Date());
        String line = stamp + "  " + message;
        uiHandler.post(() -> {
            logLines.addLast(line);
            while (logLines.size() > LOG_LINES) {
                logLines.removeFirst();
            }
            if (receiverLogView != null) {
                StringBuilder sb = new StringBuilder();
                for (String l : logLines) {
                    if (sb.length() > 0) sb.append('\n');
                    sb.append(l);
                }
                receiverLogView.setText(sb.toString());
            }
        });
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (bleClient != null) {
            bleClient.close();
        }
        if (pendantServer != null) {
            pendantServer.stop();
        }
        releaseRelayLocks();
        releaseMediaPlayer();
    }

    private View buildMinimalistUi(String initialUrl) {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.parseColor("#F5F7FA"));

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(14);
        root.setPadding(pad, pad, pad, pad);
        scroll.addView(root);

        // Title Banner
        TextView title = new TextView(this);
        title.setText("Brain2 Pendant Relay & Control");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setTextColor(Color.parseColor("#1A202C"));
        root.addView(title);

        // Mode Tabs: Normal vs Research
        LinearLayout tabRow = new LinearLayout(this);
        tabRow.setOrientation(LinearLayout.HORIZONTAL);
        tabRow.setPadding(0, dp(8), 0, dp(8));
        Button normalTabBtn = makeSmallButton("Normal Mode", "#2B6CB0");
        Button researchTabBtn = makeSmallButton("Research Mode", "#718096");
        tabRow.addView(normalTabBtn);
        tabRow.addView(researchTabBtn);
        root.addView(tabRow);

        // Research Mode Card (shown when Research Mode tab is active)
        LinearLayout researchCard = makeCard();
        researchCard.setVisibility(View.GONE);
        researchCard.addView(makeSectionHeader("Research Paper Data Collection"));

        LinearLayout researchRow = new LinearLayout(this);
        researchRow.setOrientation(LinearLayout.HORIZONTAL);
        researchRow.setPadding(0, dp(4), 0, dp(6));

        final String savedSub = prefs.getString("research_subject", "sub_01");
        final boolean savedResOn = prefs.getBoolean("research_enabled", false);

        EditText subjectInput = new EditText(this);
        subjectInput.setText(savedSub);
        subjectInput.setHint("Subject ID (e.g. sub_01)");
        subjectInput.setSingleLine(true);
        subjectInput.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        researchRow.addView(subjectInput);

        final String[] activeSubject = {savedSub};
        final String[] activeMode = {"test"};
        final boolean[] researchOn = {savedResOn};

        Button pauseResumeBtn = makeSmallButton("⏸ Pause Pendant", "#C53030");

        Button applyBtn = makeSmallButton("Apply", "#38A169");
        applyBtn.setOnClickListener(v -> {
            String s = subjectInput.getText().toString().trim();
            if (s.isEmpty()) s = "sub_01";
            activeSubject[0] = s;
            activeMode[0] = "test";
            prefs.edit().putString("research_subject", activeSubject[0]).putBoolean("research_enabled", true).apply();
            if (pendantServer != null) {
                pendantServer.setResearchState(true, activeSubject[0], "test");
            }
            pauseResumeBtn.setText("⏸ Pause Pendant");
            pauseResumeBtn.setBackgroundColor(Color.parseColor("#C53030"));
            if (researchPathView != null) {
                researchPathView.setText("PC Save Path: ShipV1\\research_data\\" + activeSubject[0] + "\\test\\");
            }
            appendLog("Applied subject -> " + activeSubject[0] + " [test] (instant rotate/resume)");
        });
        researchRow.addView(applyBtn);

        pauseResumeBtn.setOnClickListener(v -> {
            if (pendantServer == null) return;
            boolean nowPaused = !pendantServer.isPendantPaused();
            pendantServer.setPendantPaused(nowPaused);
            if (nowPaused) {
                pauseResumeBtn.setText("▶ Resume Pendant");
                pauseResumeBtn.setBackgroundColor(Color.parseColor("#2F855A"));
                appendLog("Command -> PAUSE pendant (closes current WAV & drains queue)");
            } else {
                pauseResumeBtn.setText("⏸ Pause Pendant");
                pauseResumeBtn.setBackgroundColor(Color.parseColor("#C53030"));
                appendLog("Command -> RESUME pendant (" + activeSubject[0] + ")");
            }
        });
        researchRow.addView(pauseResumeBtn);

        Button enrollBtn = makeSmallButton("Enroll (Phone Mic)", "#D69E2E");
        enrollBtn.setOnClickListener(v -> {
            if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 101);
                Toast.makeText(this, "Grant Microphone permission, then tap Enroll again", Toast.LENGTH_LONG).show();
                return;
            }
            EditText dlgInput = new EditText(this);
            dlgInput.setText(activeSubject[0]);
            dlgInput.setHint("Subject ID");
            new android.app.AlertDialog.Builder(this)
                    .setTitle("Enroll Subject (Phone Mic)")
                    .setMessage("Enter Subject ID, then tap Start. Android's green mic dot will appear. Speak solo for 1-2 min, then tap Stop.")
                    .setView(dlgInput)
                    .setPositiveButton("Start Recording", (d, w) -> {
                        String s = dlgInput.getText().toString().trim().replaceAll("[^a-zA-Z0-9_-]", "_");
                        if (s.isEmpty()) s = "sub_01";
                        activeSubject[0] = s;
                        subjectInput.setText(s);
                        startPhoneEnrollRecording(s);
                    })
                    .setNegativeButton("Cancel", null)
                    .show();
        });
        researchRow.addView(enrollBtn);
        researchCard.addView(researchRow);

        researchPathView = new TextView(this);
        researchPathView.setText("PC Save Path: ShipV1\\research_data\\sub_01\\test\\");
        researchPathView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        researchPathView.setTextColor(Color.parseColor("#4A5568"));
        researchPathView.setPadding(0, dp(2), 0, dp(4));
        researchCard.addView(researchPathView);

        Button playEnrollBtn = makeSmallButton("▶ Play Last Enroll", "#3182CE");
        playEnrollBtn.setOnClickListener(v -> {
            if (lastEnrollWavFile == null || !lastEnrollWavFile.exists()) {
                Toast.makeText(this, "No enroll recording on phone yet", Toast.LENGTH_SHORT).show();
                return;
            }
            try {
                releaseMediaPlayer();
                mediaPlayer = new android.media.MediaPlayer();
                mediaPlayer.setDataSource(lastEnrollWavFile.getAbsolutePath());
                mediaPlayer.prepare();
                mediaPlayer.start();
                Toast.makeText(this, "Playing " + lastEnrollWavFile.getName(), Toast.LENGTH_SHORT).show();
            } catch (Exception e) {
                Toast.makeText(this, "Play failed: " + e.getMessage(), Toast.LENGTH_SHORT).show();
            }
        });
        researchCard.addView(playEnrollBtn);

        normalTabBtn.setOnClickListener(v -> {
            researchOn[0] = false;
            prefs.edit().putBoolean("research_enabled", false).apply();
            researchCard.setVisibility(View.GONE);
            normalTabBtn.setBackgroundColor(Color.parseColor("#2B6CB0"));
            researchTabBtn.setBackgroundColor(Color.parseColor("#718096"));
            if (pendantServer != null) {
                pendantServer.setResearchState(false, activeSubject[0], "test");
            }
            appendLog("Switched to Normal Mode");
        });
        researchTabBtn.setOnClickListener(v -> {
            researchOn[0] = true;
            prefs.edit().putBoolean("research_enabled", true).apply();
            researchCard.setVisibility(View.VISIBLE);
            researchTabBtn.setBackgroundColor(Color.parseColor("#805AD5"));
            normalTabBtn.setBackgroundColor(Color.parseColor("#718096"));
            if (pendantServer != null) {
                pendantServer.setResearchState(true, activeSubject[0], activeMode[0]);
            }
            appendLog("Switched to Research Mode (tap Apply to tag new subject)");
        });
        if (savedResOn) {
            researchCard.setVisibility(View.VISIBLE);
            researchTabBtn.setBackgroundColor(Color.parseColor("#805AD5"));
            normalTabBtn.setBackgroundColor(Color.parseColor("#718096"));
            researchPathView.setText("PC Save Path: ShipV1\\research_data\\" + savedSub + "\\test\\");
        }
        root.addView(researchCard);

        // Card 1: Wi-Fi pendant receiver (the only ingest path now)
        LinearLayout pendantCard = makeCard();
        pendantCard.addView(makeSectionHeader("1. Pendant → Phone (Wi-Fi receiver)"));

        receiverStatusView = new TextView(this);
        receiverStatusView.setText("Receiver: starting on port " + PENDANT_PORT + " ...");
        receiverStatusView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        receiverStatusView.setTypeface(Typeface.DEFAULT_BOLD);
        receiverStatusView.setTextColor(Color.parseColor("#2D3748"));
        pendantCard.addView(receiverStatusView);

        pendantHealthView = new TextView(this);
        pendantHealthView.setText("Pendant: waiting for first contact...");
        pendantHealthView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        pendantHealthView.setTypeface(Typeface.DEFAULT_BOLD);
        pendantHealthView.setTextColor(Color.parseColor("#718096"));
        pendantHealthView.setPadding(0, dp(2), 0, dp(2));
        pendantCard.addView(pendantHealthView);

        TextView pendantLogHeader = new TextView(this);
        pendantLogHeader.setText("Pendant Live Logs (over Wi-Fi):");
        pendantLogHeader.setTypeface(Typeface.DEFAULT_BOLD);
        pendantLogHeader.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        pendantLogHeader.setTextColor(Color.parseColor("#4A5568"));
        pendantLogHeader.setPadding(0, dp(4), 0, 0);
        pendantCard.addView(pendantLogHeader);

        pendantLogView = new TextView(this);
        pendantLogView.setText("(waiting for pendant...)");
        pendantLogView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        pendantLogView.setTypeface(Typeface.MONOSPACE);
        pendantLogView.setTextColor(Color.parseColor("#2D3748"));
        pendantLogView.setPadding(0, dp(2), 0, dp(4));
        pendantCard.addView(pendantLogView);

        lastChunkView = new TextView(this);
        lastChunkView.setText(lastChunkText);
        lastChunkView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        lastChunkView.setTextColor(Color.parseColor("#4A5568"));
        lastChunkView.setPadding(0, dp(4), 0, dp(4));
        pendantCard.addView(lastChunkView);

        queueStatusView = new TextView(this);
        queueStatusView.setPadding(0, dp(2), 0, dp(6));
        queueStatusView.setTypeface(Typeface.DEFAULT_BOLD);
        queueStatusView.setTextColor(Color.parseColor("#2B6CB0"));
        pendantCard.addView(queueStatusView);

        LinearLayout queueBtnRow = new LinearLayout(this);
        queueBtnRow.setOrientation(LinearLayout.HORIZONTAL);

        Button syncBtn = makeButton("Sync → Server", "#2B6CB0");
        syncBtn.setOnClickListener(v -> syncPendingQueueToServer());
        queueBtnRow.addView(syncBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        View spacer1 = new View(this);
        queueBtnRow.addView(spacer1, new LinearLayout.LayoutParams(dp(6), dp(1)));

        Button importBtn = makeButton("Pick WAV", "#4A5568");
        importBtn.setOnClickListener(v -> openWavFilePicker());
        queueBtnRow.addView(importBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        pendantCard.addView(queueBtnRow);

        paidCheckBox = new CheckBox(this);
        paidCheckBox.setText("Authorize Vertex STT (--paid) when syncing new uncached audio");
        paidCheckBox.setChecked(true);
        paidCheckBox.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        pendantCard.addView(paidCheckBox);

        // Live event log - without this the relay is a black box.
        receiverLogView = new TextView(this);
        receiverLogView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        receiverLogView.setTypeface(Typeface.MONOSPACE);
        receiverLogView.setTextColor(Color.parseColor("#2D3748"));
        receiverLogView.setBackgroundColor(Color.parseColor("#F7FAFC"));
        receiverLogView.setPadding(dp(8), dp(8), dp(8), dp(8));
        receiverLogView.setMinLines(4);
        pendantCard.addView(receiverLogView);

        root.addView(pendantCard);

        // Card 2: PC Server Connection & Status
        LinearLayout serverCard = makeCard();
        serverCard.addView(makeSectionHeader("2. Brain2 Server URL (Cloudflare / LAN)"));

        LinearLayout urlRow = new LinearLayout(this);
        urlRow.setOrientation(LinearLayout.HORIZONTAL);

        serverUrlInput = new EditText(this);
        serverUrlInput.setText(initialUrl);
        serverUrlInput.setHint("https://xxxx.trycloudflare.com");
        serverUrlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        serverUrlInput.setSingleLine(true);
        urlRow.addView(serverUrlInput, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        Button connectBtn = makeButton("Refresh", "#2F855A");
        connectBtn.setOnClickListener(v -> {
            String url = serverUrlInput.getText().toString().trim();
            prefs.edit().putString("server_url", url).apply();
            apiClient.setBaseUrl(url);
            refreshAll();
        });
        urlRow.addView(connectBtn);
        serverCard.addView(urlRow);

        serverStatusView = new TextView(this);
        serverStatusView.setPadding(0, dp(6), 0, 0);
        serverStatusView.setText("Connecting to server...");
        serverStatusView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        serverStatusView.setTextColor(Color.parseColor("#2D3748"));
        serverCard.addView(serverStatusView);

        root.addView(serverCard);

        // Card 3: Review Queue & Audio Playback
        LinearLayout reviewHeaderCard = makeCard();
        reviewHeaderCard.addView(makeSectionHeader("3. Review Queue (Tap Play to Hear Exact Span)"));
        reviewListContainer = new LinearLayout(this);
        reviewListContainer.setOrientation(LinearLayout.VERTICAL);
        reviewHeaderCard.addView(reviewListContainer);
        root.addView(reviewHeaderCard);

        return scroll;
    }

    private void scheduleAutoSync() {
        uiHandler.removeCallbacks(autoSyncRunnable);
        uiHandler.postDelayed(autoSyncRunnable, 10000);
    }

    private void updateLocalQueueBadge() {
        int count = pendantServer != null ? pendantServer.countPendingWavs() : 0;
        queueStatusView.setText("Pending chunks on phone: " + count);
    }

    private void refreshAll() {
        updateLocalQueueBadge();
        serverStatusView.setText("Refreshing server status...");
        worker.execute(() -> {
            try {
                JSONObject st = apiClient.fetchStatus();
                JSONObject counts = st.optJSONObject("counts");
                int recCount = counts != null ? counts.optInt("recording", 0) : 0;
                int sessCount = counts != null ? counts.optInt("session", 0) : 0;
                int segCount = counts != null ? counts.optInt("segment", 0) : 0;
                int pendingRev = st.optInt("pending_review_candidate_rows", 0);

                List<ServerApiClient.ReviewTurn> turns = apiClient.fetchReviewQueue(25);
                uiHandler.post(() -> {
                    serverStatusView.setText("Server OK — Recordings: " + recCount +
                            " | Sessions: " + sessCount +
                            " | Segments: " + segCount +
                            " | Review Rows: " + pendingRev);
                    renderReviewQueue(turns);
                });
            } catch (Exception e) {
                uiHandler.post(() -> serverStatusView.setText("Server unreachable (" + apiClient.getBaseUrl() + "): " + e.getMessage()));
            }
        });
    }

    private void renderReviewQueue(List<ServerApiClient.ReviewTurn> turns) {
        reviewListContainer.removeAllViews();
        if (turns.isEmpty()) {
            TextView empty = new TextView(this);
            empty.setText("No unresolved turns in review queue!");
            empty.setPadding(0, dp(8), 0, dp(8));
            reviewListContainer.addView(empty);
            return;
        }

        for (ServerApiClient.ReviewTurn t : turns) {
            LinearLayout itemBox = new LinearLayout(this);
            itemBox.setOrientation(LinearLayout.VERTICAL);
            itemBox.setPadding(dp(10), dp(10), dp(10), dp(10));
            itemBox.setBackgroundColor(Color.parseColor("#EDF2F7"));
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            lp.setMargins(0, dp(6), 0, dp(6));
            itemBox.setLayoutParams(lp);

            TextView quote = new TextView(this);
            quote.setText("\"" + t.text + "\"");
            quote.setTypeface(Typeface.DEFAULT_BOLD);
            quote.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
            quote.setTextColor(Color.parseColor("#1A202C"));
            itemBox.addView(quote);

            TextView meta = new TextView(this);
            meta.setText("Label: " + t.ownerLabel + " (spatial: " + t.spatialLabel + ") | " +
                    t.spanText + "\nFlags: " + t.flagsText);
            meta.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
            meta.setTextColor(Color.parseColor("#4A5568"));
            meta.setPadding(0, dp(4), 0, dp(6));
            itemBox.addView(meta);

            LinearLayout btnRow = new LinearLayout(this);
            btnRow.setOrientation(LinearLayout.HORIZONTAL);

            Button playBtn = makeSmallButton("▶ Play", "#3182CE");
            playBtn.setOnClickListener(v -> playSegmentClip(t.turnId));
            btnRow.addView(playBtn);

            Button ownerBtn = makeSmallButton("✓ Owner", "#2F855A");
            ownerBtn.setOnClickListener(v -> applyCorrection(t.turnId, "owner", "accepted"));
            btnRow.addView(ownerBtn);

            Button otherBtn = makeSmallButton("Other", "#D69E2E");
            otherBtn.setOnClickListener(v -> applyCorrection(t.turnId, "other", "accepted"));
            btnRow.addView(otherBtn);

            Button noiseBtn = makeSmallButton("✕ Noise", "#C53030");
            noiseBtn.setOnClickListener(v -> applyCorrection(t.turnId, "noise", "accepted"));
            btnRow.addView(noiseBtn);

            itemBox.addView(btnRow);
            reviewListContainer.addView(itemBox);
        }
    }

    private void playSegmentClip(String turnId) {
        String url = apiClient.getClipUrl(turnId);
        Toast.makeText(this, "Streaming clip " + turnId.substring(0, Math.min(8, turnId.length())) + "...", Toast.LENGTH_SHORT).show();
        worker.execute(() -> {
            try {
                releaseMediaPlayer();
                MediaPlayer mp = new MediaPlayer();
                mp.setAudioAttributes(new AudioAttributes.Builder()
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .build());
                mp.setDataSource(url);
                mp.setOnPreparedListener(MediaPlayer::start);
                mp.setOnCompletionListener(player -> releaseMediaPlayer());
                mp.prepareAsync();
                mediaPlayer = mp;
            } catch (Exception e) {
                uiHandler.post(() -> Toast.makeText(this, "Playback error: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        });
    }

    private synchronized void releaseMediaPlayer() {
        if (mediaPlayer != null) {
            try {
                mediaPlayer.stop();
            } catch (Exception ignored) {
            }
            try {
                mediaPlayer.release();
            } catch (Exception ignored) {
            }
            mediaPlayer = null;
        }
    }

    private void applyCorrection(String turnId, String label, String status) {
        worker.execute(() -> {
            try {
                apiClient.submitCorrection(turnId, label, status);
                uiHandler.post(() -> {
                    Toast.makeText(this, "Marked " + label + " (" + status + ")", Toast.LENGTH_SHORT).show();
                    refreshAll();
                });
            } catch (Exception e) {
                uiHandler.post(() -> Toast.makeText(this, "Correction failed: " + e.getMessage(), Toast.LENGTH_LONG).show());
            }
        });
    }

    private volatile boolean syncingNow = false;
    private final Runnable autoSyncRunnable = this::syncPendingQueueToServer;

    private synchronized void syncPendingQueueToServer() {
        if (syncingNow) {
            return;
        }
        File[] wavs = queueDir.listFiles((dir, name) -> name.toLowerCase().endsWith(".wav"));
        if (wavs == null || wavs.length == 0) {
            updateLocalQueueBadge();
            return;
        }
        syncingNow = true;
        uiHandler.removeCallbacks(autoSyncRunnable);
        Arrays.sort(wavs);
        boolean allowPaid = paidCheckBox.isChecked();
        queueStatusView.setText("Syncing " + wavs.length + " chunk(s) to PC server...");
        appendLog("sync " + wavs.length + " chunk(s) -> " + apiClient.getBaseUrl());

        worker.execute(() -> {
            int synced = 0;
            try {
                for (File wav : wavs) {
                    String base = wav.getName().substring(0, wav.getName().length() - 4);
                    File csv = new File(queueDir, base + ".csv");
                    File meta = new File(queueDir, wav.getName() + ".meta");
                    if (wav.length() <= 2400 * 4 + 44) {
                        // Drop empty/sub-50ms stub WAVs so they never block the queue
                        wav.delete();
                        if (csv.exists()) csv.delete();
                        if (meta.exists()) meta.delete();
                        continue;
                    }
                    try {
                        long wallMs = System.currentTimeMillis();
                        String rSubject = null;
                        String rMode = "test";
                        if (meta.exists()) {
                            try {
                                String txt = new String(Files.readAllBytes(meta.toPath()), StandardCharsets.UTF_8).trim();
                                String[] lines = txt.split("\\r?\\n");
                                if (lines.length >= 1 && !lines[0].trim().isEmpty()) {
                                    wallMs = Long.parseLong(lines[0].trim());
                                }
                                if (lines.length >= 2 && !lines[1].trim().isEmpty()) {
                                    rSubject = lines[1].trim();
                                }
                                if (lines.length >= 3 && !lines[2].trim().isEmpty()) {
                                    rMode = lines[2].trim();
                                }
                            } catch (Exception ignored) {
                            }
                        }
                        // Fallback: if .meta was missing or incomplete, also check if the filename itself
                        // carries _<subject>_<mode>.wav (e.g. REC_00014_1794750321487_sub_01_test.wav)
                        if (rSubject == null) {
                            int u1 = base.indexOf('_');
                            int u2 = (u1 > 0) ? base.indexOf('_', u1 + 1) : -1;
                            int u3 = (u2 > 0) ? base.indexOf('_', u2 + 1) : -1;
                            int uLast = base.lastIndexOf('_');
                            if (u3 > 0 && uLast > u3) {
                                rSubject = base.substring(u3 + 1, uLast);
                                rMode = base.substring(uLast + 1);
                            }
                        }
                        if (rSubject != null) {
                            apiClient.uploadResearchChunkMultipart(wav, csv.exists() ? csv : null, wallMs, rSubject, rMode);
                            appendLog("sent [research " + rSubject + "/" + rMode + "] " + wav.getName() + " " + fmtBytes(wav.length()));
                        } else {
                            apiClient.uploadChunkMultipart(wav, csv.exists() ? csv : null, wallMs, allowPaid);
                            appendLog("sent " + wav.getName() + " " + fmtBytes(wav.length()));
                        }
                        wav.delete();
                        if (csv.exists()) csv.delete();
                        if (meta.exists()) meta.delete();
                        synced++;
                    } catch (Exception e) {
                        final String err = e.getMessage();
                        appendLog("sync failed (" + wav.getName() + "): " + err);
                        if (err != null && err.startsWith("HTTP 400:")) {
                            // Skip rejected file so it doesn't block valid files behind it, but do NOT delete audio
                            continue;
                        }
                        uiHandler.post(() -> Toast.makeText(this, "Sync paused: " + err, Toast.LENGTH_LONG).show());
                        break;
                    }
                }
            } finally {
                syncingNow = false;
            }
            final int totalSynced = synced;
            final boolean stillPending = pendantServer != null && pendantServer.countPendingWavs() > 0;
            uiHandler.post(() -> {
                if (totalSynced > 0) {
                    Toast.makeText(this, "Synced " + totalSynced + " session(s) to server!", Toast.LENGTH_SHORT).show();
                }
                refreshAll();
                if (stillPending) {
                    appendLog("retrying sync in 10 s");
                    scheduleAutoSync();
                }
            });
        });
    }

    private void openWavFilePicker() {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("*/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(Intent.createChooser(intent, "Select REC_*.wav file"), PICK_WAV_REQUEST);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == PICK_WAV_REQUEST && resultCode == RESULT_OK && data != null && data.getData() != null) {
            Uri uri = data.getData();
            worker.execute(() -> {
                try {
                    String name = "REC_" + System.currentTimeMillis() + ".wav";
                    File dest = new File(queueDir, name);
                    try (InputStream is = getContentResolver().openInputStream(uri);
                         FileOutputStream fos = new FileOutputStream(dest)) {
                        if (is != null) {
                            byte[] buf = new byte[8192];
                            int n;
                            while ((n = is.read(buf)) > 0) {
                                fos.write(buf, 0, n);
                            }
                        }
                    }
                    long wallMs = System.currentTimeMillis();
                    File meta = new File(queueDir, name + ".meta");
                    try (FileOutputStream mf = new FileOutputStream(meta)) {
                        mf.write(Long.toString(wallMs).getBytes(StandardCharsets.UTF_8));
                    }
                    uiHandler.post(() -> {
                        Toast.makeText(this, "Queued " + name + " on phone!", Toast.LENGTH_SHORT).show();
                        updateLocalQueueBadge();
                        syncPendingQueueToServer();
                    });
                } catch (Exception e) {
                    uiHandler.post(() -> Toast.makeText(this, "Import error: " + e.getMessage(), Toast.LENGTH_LONG).show());
                }
            });
        }
    }

    private void startPendantHealthTicker() {
        uiHandler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (pendantServer != null && pendantHealthView != null) {
                    long last = pendantServer.getLastContactMs();
                    if (last == 0) {
                        pendantHealthView.setText("Pendant: waiting for first contact...");
                        pendantHealthView.setTextColor(Color.parseColor("#718096"));
                    } else {
                        long ageSec = Math.max(0, (System.currentTimeMillis() - last) / 1000);
                        if (ageSec <= 20) {
                            pendantHealthView.setText("Pendant: CONNECTED (" + ageSec + "s ago)");
                            pendantHealthView.setTextColor(Color.parseColor("#2F855A"));
                        } else {
                            pendantHealthView.setText("Pendant: UNREACHABLE (last seen " + ageSec + "s ago)");
                            pendantHealthView.setTextColor(Color.parseColor("#C53030"));
                        }
                    }
                }
                uiHandler.postDelayed(this, 2000);
            }
        }, 2000);
    }

    private void startPhoneEnrollRecording(String subject) {
        final int sampleRate = 16000;
        final int bufSize = Math.max(
                android.media.AudioRecord.getMinBufferSize(
                        sampleRate,
                        android.media.AudioFormat.CHANNEL_IN_MONO,
                        android.media.AudioFormat.ENCODING_PCM_16BIT),
                4096);
        final android.media.AudioRecord recorder;
        try {
            recorder = new android.media.AudioRecord(
                    android.media.MediaRecorder.AudioSource.MIC,
                    sampleRate,
                    android.media.AudioFormat.CHANNEL_IN_MONO,
                    android.media.AudioFormat.ENCODING_PCM_16BIT,
                    bufSize);
        } catch (SecurityException se) {
            Toast.makeText(this, "Microphone permission denied", Toast.LENGTH_LONG).show();
            return;
        }
        if (recorder.getState() != android.media.AudioRecord.STATE_INITIALIZED) {
            Toast.makeText(this, "Failed to initialize phone microphone", Toast.LENGTH_LONG).show();
            return;
        }

        final long wallMs = System.currentTimeMillis();
        final String wavName = "ENROLL_" + wallMs + "_" + subject + "_enroll.wav";
        File previewDir = getExternalFilesDir("enroll_preview");
        if (previewDir == null) previewDir = new File(getFilesDir(), "enroll_preview");
        if (!previewDir.exists()) previewDir.mkdirs();
        final File previewWav = new File(previewDir, wavName);
        final File tempPcm = new File(previewDir, wavName + ".pcm");
        final boolean[] recording = {true};

        recorder.startRecording();
        appendLog("PHONE MIC ENROLL STARTED -> " + subject);

        worker.execute(() -> {
            byte[] buf = new byte[bufSize];
            long pcmBytes = 0;
            try (FileOutputStream fos = new FileOutputStream(tempPcm)) {
                while (recording[0]) {
                    int n = recorder.read(buf, 0, buf.length);
                    if (n > 0) {
                        fos.write(buf, 0, n);
                        pcmBytes += n;
                    }
                }
            } catch (Exception e) {
                appendLog("Enroll write error: " + e.getMessage());
            } finally {
                try { recorder.stop(); } catch (Exception ignored) {}
                recorder.release();
            }

            try (FileOutputStream wos = new FileOutputStream(previewWav);
                 java.io.FileInputStream pis = new java.io.FileInputStream(tempPcm)) {
                long totalDataLen = pcmBytes + 36;
                long byteRate = sampleRate * 2L;
                byte[] hdr = new byte[44];
                hdr[0]='R'; hdr[1]='I'; hdr[2]='F'; hdr[3]='F';
                hdr[4]=(byte)(totalDataLen & 0xff); hdr[5]=(byte)((totalDataLen>>8)&0xff);
                hdr[6]=(byte)((totalDataLen>>16)&0xff); hdr[7]=(byte)((totalDataLen>>24)&0xff);
                hdr[8]='W'; hdr[9]='A'; hdr[10]='V'; hdr[11]='E';
                hdr[12]='f'; hdr[13]='m'; hdr[14]='t'; hdr[15]=' ';
                hdr[16]=16; hdr[20]=1; hdr[22]=1;
                hdr[24]=(byte)(sampleRate & 0xff); hdr[25]=(byte)((sampleRate>>8)&0xff);
                hdr[26]=(byte)((sampleRate>>16)&0xff); hdr[27]=(byte)((sampleRate>>24)&0xff);
                hdr[28]=(byte)(byteRate & 0xff); hdr[29]=(byte)((byteRate>>8)&0xff);
                hdr[30]=(byte)((byteRate>>16)&0xff); hdr[31]=(byte)((byteRate>>24)&0xff);
                hdr[32]=2; hdr[34]=16;
                hdr[36]='d'; hdr[37]='a'; hdr[38]='t'; hdr[39]='a';
                hdr[40]=(byte)(pcmBytes & 0xff); hdr[41]=(byte)((pcmBytes>>8)&0xff);
                hdr[42]=(byte)((pcmBytes>>16)&0xff); hdr[43]=(byte)((pcmBytes>>24)&0xff);
                wos.write(hdr);
                byte[] copyBuf = new byte[8192];
                int r;
                while ((r = pis.read(copyBuf)) > 0) wos.write(copyBuf, 0, r);
            } catch (Exception e) {
                appendLog("Enroll WAV wrap error: " + e.getMessage());
            }
            tempPcm.delete();

            lastEnrollWavFile = previewWav;
            final long finalBytes = previewWav.length();
            final double durSec = Math.max(0.0, (finalBytes - 44) / (sampleRate * 2.0));
            uiHandler.post(() -> showEnrollReviewDialog(subject, wallMs, wavName, previewWav, finalBytes, durSec));
        });

        new android.app.AlertDialog.Builder(this)
                .setTitle("Enrolling (Phone Mic): " + subject)
                .setMessage("Phone mic is recording (green dot active). Speak solo for 1-2 min, then tap Stop to preview.")
                .setCancelable(false)
                .setPositiveButton("Stop & Preview", (d, w) -> recording[0] = false)
                .show();
    }

    private void showEnrollReviewDialog(String subject, long wallMs, String wavName, File previewWav, long finalBytes, double durSec) {
        String msg = String.format(Locale.US,
                "Subject: %s\nDuration: %.1f s (%s)\nPhone Path:\n%s\n\nTap Play to listen before confirming!",
                subject, durSec, fmtBytes(finalBytes), previewWav.getAbsolutePath());

        android.app.AlertDialog dlg = new android.app.AlertDialog.Builder(this)
                .setTitle("Review Enroll Recording")
                .setMessage(msg)
                .setCancelable(false)
                .setNeutralButton("▶ Play", null)
                .setPositiveButton("✓ Confirm & Save", (d, w) -> {
                    releaseMediaPlayer();
                    worker.execute(() -> {
                        try {
                            File qPart = new File(queueDir, wavName + ".part");
                            File qWav = new File(queueDir, wavName);
                            File qMeta = new File(queueDir, wavName + ".meta");
                            try (java.io.FileInputStream fis = new java.io.FileInputStream(previewWav);
                                 FileOutputStream fos = new FileOutputStream(qPart)) {
                                byte[] b = new byte[8192];
                                int n;
                                while ((n = fis.read(b)) > 0) fos.write(b, 0, n);
                            }
                            try (FileOutputStream mf = new FileOutputStream(qMeta)) {
                                mf.write((wallMs + "\n" + subject + "\nenroll").getBytes(StandardCharsets.UTF_8));
                            }
                            if (qWav.exists()) qWav.delete();
                            qPart.renameTo(qWav);
                            uiHandler.post(() -> {
                                appendLog("ENROLL CONFIRMED (" + fmtBytes(finalBytes) + ") -> " + wavName);
                                updateLocalQueueBadge();
                                syncPendingQueueToServer();
                            });
                        } catch (Exception e) {
                            appendLog("Enroll confirm error: " + e.getMessage());
                        }
                    });
                })
                .setNegativeButton("✕ Discard", (d, w) -> {
                    releaseMediaPlayer();
                    previewWav.delete();
                    appendLog("ENROLL DISCARDED -> " + wavName);
                })
                .create();

        dlg.setOnShowListener(dialogInterface -> {
            Button playBtn = dlg.getButton(android.app.AlertDialog.BUTTON_NEUTRAL);
            playBtn.setOnClickListener(v -> {
                try {
                    releaseMediaPlayer();
                    mediaPlayer = new MediaPlayer();
                    mediaPlayer.setDataSource(previewWav.getAbsolutePath());
                    mediaPlayer.prepare();
                    mediaPlayer.start();
                    Toast.makeText(this, "Playing enroll preview...", Toast.LENGTH_SHORT).show();
                } catch (Exception e) {
                    Toast.makeText(this, "Play error: " + e.getMessage(), Toast.LENGTH_SHORT).show();
                }
            });
        });
        dlg.show();
    }

    @Override
    public void onBleStatusChanged(String status) {
        appendLog("ble(legacy): " + status);
    }

    @Override
    public void onBleFileProgress(String filename, long receivedBytes, long totalBytes) {
        // BLE is retired; kept only to satisfy the legacy listener interface.
    }

    @Override
    public void onBleFileCompleted(String filename, long bytes, long wallStartMs) {
        appendLog("ble(legacy) completed " + filename);
    }

    @Override
    public void onChunkReceived(String filename, long bytes, long wallStartMs) {
        String when = new SimpleDateFormat("HH:mm:ss", Locale.US).format(new Date(wallStartMs));
        lastChunkText = "Last chunk: " + filename + "\n"
                + fmtBytes(bytes) + " starting " + when
                + (bytes == 11520044L ? "  (exactly 60 s)" : "  (! expected 11520044 B)");
        uiHandler.post(() -> {
            lastChunkView.setText(lastChunkText);
            updateLocalQueueBadge();
            scheduleAutoSync();
        });
        appendLog("RECEIVED " + filename + " " + fmtBytes(bytes));
        if (filename.toLowerCase().endsWith(".wav")) {
            uiHandler.post(this::syncPendingQueueToServer);
        }
    }

    @Override
    public void onReceiverLog(String message) {
        if (message != null && message.startsWith("Pendant receiver listening")) {
            String ip = PendantReceiverServer.getLocalIpAddress();
            uiHandler.post(() -> receiverStatusView.setText(
                    "Receiver: LISTENING on " + ip + ":" + PENDANT_PORT));
            uiHandler.post(() -> receiverStatusView.setTextColor(Color.parseColor("#2F855A")));
        }
        appendLog(message);
    }

    private static String fmtBytes(long bytes) {
        if (bytes >= 1024L * 1024L) {
            return String.format(Locale.US, "%.1f MB", bytes / (1024.0 * 1024.0));
        }
        if (bytes >= 1024L) {
            return String.format(Locale.US, "%.0f KB", bytes / 1024.0);
        }
        return bytes + " B";
    }

    private LinearLayout makeCard() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int p = dp(12);
        card.setPadding(p, p, p, p);
        card.setBackgroundColor(Color.WHITE);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.setMargins(0, dp(8), 0, dp(8));
        card.setLayoutParams(lp);
        return card;
    }

    private TextView makeSectionHeader(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        tv.setTextColor(Color.parseColor("#2D3748"));
        tv.setPadding(0, 0, 0, dp(6));
        return tv;
    }

    private Button makeButton(String text, String hexColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(hexColor));
        b.setAllCaps(false);
        return b;
    }

    private Button makeSmallButton(String text, String hexColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(hexColor));
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                0, dp(38), 1f);
        lp.setMargins(dp(3), 0, dp(3), 0);
        b.setLayoutParams(lp);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(4), 0, dp(4), 0);
        return b;
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }
}
