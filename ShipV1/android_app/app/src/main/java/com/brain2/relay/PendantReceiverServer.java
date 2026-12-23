package com.brain2.relay;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;

/**
 * Battery-first local HTTP receiver running on the phone (default port 8080).
 *
 * The ESP32-S3 pendant uploads closed session files (REC_xxxx.wav + .csv/.json)
 * directly to the phone over Wi-Fi hotspot / local link via:
 *   POST /upload  (or /pendant/upload)
 *   Headers:
 *     X-Filename: REC_0001_2618.wav
 *     Content-Length: <bytes>
 *
 * The phone stamps its own exact wall-clock time (System.currentTimeMillis())
 * the moment the WAV arrives, stores it in the local pending_chunks/ directory,
 * and replies 200 OK immediately so the pendant can sleep its radio.
 */
public class PendantReceiverServer {
    public interface Listener {
        void onChunkReceived(String filename, long bytes, long wallStartMs);
        void onReceiverLog(String message);
        void onPendantLog(String message);
    }

    private final int port;
    private final File queueDir;
    private final Listener listener;
    private volatile boolean running = false;
    private ServerSocket serverSocket;
    private Thread acceptThread;

    private volatile boolean researchEnabled = false;
    private volatile String researchSubject = "sub_01";
    private volatile String researchMode = "test";
    private volatile boolean pendantPaused = false;
    private volatile int cmdSeq = 1;
    private volatile OutputStream activeUploadOut = null;

    private volatile long lastContactMs = 0;

    public long getLastContactMs() {
        return lastContactMs;
    }

    public boolean isPendantPaused() {
        return pendantPaused;
    }

    public synchronized void setPendantPaused(boolean paused) {
        this.pendantPaused = paused;
        this.cmdSeq++;
        pushInFlightState();
    }

    public synchronized void setResearchState(boolean enabled, String subject, String mode) {
        this.researchEnabled = enabled;
        this.researchSubject = (subject == null || subject.trim().isEmpty())
                ? "sub_01" : subject.trim().replaceAll("[^a-zA-Z0-9_-]", "_");
        this.researchMode = ("enroll".equalsIgnoreCase(mode)) ? "enroll" : "test";
        this.pendantPaused = false;
        this.cmdSeq++;
        pushInFlightState();
    }

    private void pushInFlightState() {
        OutputStream uOut = this.activeUploadOut;
        if (uOut != null) {
            try {
                byte[] line = (helloPayload() + "\n").getBytes(StandardCharsets.UTF_8);
                uOut.write(line);
                uOut.flush();
            } catch (Exception ignored) {
            }
        }
    }

    private String helloPayload() {
        return "{\"ok\":true,\"epoch_ms\":" + System.currentTimeMillis()
                + ",\"research\":" + researchEnabled
                + ",\"subject\":\"" + researchSubject + "\""
                + ",\"mode\":\"" + researchMode + "\""
                + ",\"paused\":" + pendantPaused
                + ",\"cmd_seq\":" + cmdSeq + "}";
    }

    public PendantReceiverServer(int port, File queueDir, Listener listener) {
        this.port = port;
        this.queueDir = queueDir;
        this.listener = listener;
        if (!queueDir.exists()) {
            queueDir.mkdirs();
        }
    }

    public synchronized void start() {
        if (running) return;
        running = true;
        acceptThread = new Thread(this::acceptLoop, "PendantReceiverAccept");
        acceptThread.setDaemon(true);
        acceptThread.start();
    }

    public synchronized void stop() {
        running = false;
        if (serverSocket != null) {
            try {
                serverSocket.close();
            } catch (IOException ignored) {
            }
        }
    }

    public int getPort() {
        return port;
    }

    private void acceptLoop() {
        try {
            serverSocket = new ServerSocket(port);
            log("Pendant receiver listening on port " + port);
            while (running) {
                Socket client = serverSocket.accept();
                Thread t = new Thread(() -> handleClient(client), "PendantClientWorker");
                t.setDaemon(true);
                t.start();
            }
        } catch (IOException e) {
            if (running) {
                log("Receiver error: " + e.getMessage());
            }
        }
    }

    private void handleClient(Socket socket) {
        try (Socket s = socket) {
            s.setSoTimeout(30000);
            BufferedInputStream in = new BufferedInputStream(s.getInputStream());
            OutputStream out = s.getOutputStream();

            String requestLine = readLine(in);
            if (requestLine == null || requestLine.isEmpty()) {
                return;
            }
            String[] parts = requestLine.split(" ");
            String method = parts.length > 0 ? parts[0] : "";
            String path = parts.length > 1 ? parts[1] : "/";

            Map<String, String> headers = new HashMap<>();
            String line;
            while ((line = readLine(in)) != null && !line.isEmpty()) {
                int colon = line.indexOf(':');
                if (colon > 0) {
                    String k = line.substring(0, colon).trim().toLowerCase();
                    String v = line.substring(colon + 1).trim();
                    headers.put(k, v);
                }
            }

            if ("GET".equalsIgnoreCase(method) && ("/status".equals(path) || "/".equals(path))) {
                sendJson(out, 200, "{\"ok\":true,\"role\":\"brain2_phone_relay\",\"queued\":" + countPendingWavs() + "}");
                return;
            }

            // Clock sync & state poll endpoint. The pendant polls this every 3s
            // when idle so subject/mode switches take effect immediately.
            if ("GET".equalsIgnoreCase(method) && "/hello".equals(path)) {
                lastContactMs = System.currentTimeMillis();
                sendJson(out, 200, helloPayload());
                return;
            }

            if ("POST".equalsIgnoreCase(method) && "/pendant-log".equals(path)) {
                lastContactMs = System.currentTimeMillis();
                int cl = 0;
                if (headers.containsKey("content-length")) {
                    try { cl = Integer.parseInt(headers.get("content-length")); } catch (NumberFormatException ignored) {}
                }
                byte[] lbuf = new byte[Math.min(Math.max(cl, 0), 2048)];
                int got = 0;
                while (got < lbuf.length) {
                    int n = in.read(lbuf, got, lbuf.length - got);
                    if (n <= 0) break;
                    got += n;
                }
                String msg = new String(lbuf, 0, got, StandardCharsets.UTF_8).trim();
                if (!msg.isEmpty() && listener != null) {
                    listener.onPendantLog(msg);
                }
                sendJson(out, 200, "{\"ok\":true}");
                return;
            }

            if (!"POST".equalsIgnoreCase(method)) {
                sendJson(out, 405, "{\"error\":\"Method not allowed\"}");
                return;
            }

            int contentLength = 0;
            if (headers.containsKey("content-length")) {
                try {
                    contentLength = Integer.parseInt(headers.get("content-length"));
                } catch (NumberFormatException ignored) {
                }
            }

            String rawName = headers.getOrDefault("x-filename", "");
            if (rawName.isEmpty()) {
                rawName = "REC_" + System.currentTimeMillis() + ".wav";
            }
            String safeName = new File(rawName).getName().replaceAll("[^a-zA-Z0-9._-]", "_");
            if (safeName.isEmpty()) {
                safeName = "REC_" + System.currentTimeMillis() + ".wav";
            }

            File partFile = new File(queueDir, safeName + ".part");
            File destFile = new File(queueDir, safeName);
            lastContactMs = System.currentTimeMillis();
            log("POST " + safeName + " (" + contentLength + " B)");
            long received = 0;
            activeUploadOut = out;
            try (FileOutputStream fos = new FileOutputStream(partFile)) {
                byte[] buf = new byte[65536];
                while (received < contentLength) {
                    int toRead = (int) Math.min(buf.length, contentLength - received);
                    int n = in.read(buf, 0, toRead);
                    if (n <= 0) break;
                    fos.write(buf, 0, n);
                    received += n;
                    lastContactMs = System.currentTimeMillis();
                }
            } finally {
                activeUploadOut = null;
            }

            // A short body means the pendant died mid-transfer. Discard the partial
            // .part file so the pendant will re-send the full 11.52 MB file cleanly.
            if (contentLength > 0 && received < contentLength) {
                log("TRUNCATED " + safeName + ": got " + received
                        + " of " + contentLength + " B (discarded partial)");
                partFile.delete();
                return;
            }

            // The pendant bakes the real wall-clock epoch (and optional subject/mode) into the filename:
            //   REC_<seq>_<epoch_ms>.wav  or  REC_<seq>_<epoch_ms>_<subject>_<mode>.wav
            long nowMs = System.currentTimeMillis();
            long wallStartMs = nowMs;
            String parsedSubject = null;
            String parsedMode = null;
            if (safeName.toLowerCase().endsWith(".wav") && received > 44) {
                long parsedEpoch = 0;
                try {
                    String base = safeName.substring(0, safeName.length() - 4);
                    // Format: REC_<seq>_<epoch_ms> or REC_<seq>_<epoch_ms>_<subject>_<mode>
                    // Note: <subject> itself may contain underscores (e.g. sub_01), so parse
                    // seq and epoch from the front, and mode from the last underscore!
                    int firstU = base.indexOf('_');
                    int secondU = (firstU > 0) ? base.indexOf('_', firstU + 1) : -1;
                    if (secondU > 0) {
                        int thirdU = base.indexOf('_', secondU + 1);
                        String epochStr = (thirdU > 0) ? base.substring(secondU + 1, thirdU) : base.substring(secondU + 1);
                        long candidate = Long.parseLong(epochStr);
                        if (candidate > 1700000000000L && candidate <= nowMs + 60000L) {
                            parsedEpoch = candidate;
                        }
                        if (thirdU > 0) {
                            int lastU = base.lastIndexOf('_');
                            if (lastU > thirdU) {
                                parsedSubject = base.substring(thirdU + 1, lastU);
                                parsedMode = base.substring(lastU + 1);
                            }
                        }
                    }
                } catch (Exception ignored) {
                }
                if (parsedEpoch > 0) {
                    wallStartMs = parsedEpoch;
                } else {
                    // 48 kHz stereo 16-bit = 192,000 bytes/sec (192 bytes/ms)
                    long estDurationMs = (received - 44) / 192;
                    if (estDurationMs > 0 && estDurationMs < 7200000L) {
                        wallStartMs = nowMs - estDurationMs;
                    }
                }
                // Never overwrite a different queued recording that shares the same filename
                // (e.g. REC_00001_0.wav before clock sync). If length matches, it is an idempotent retry.
                if (destFile.exists() && destFile.length() != received) {
                    String stem = safeName.substring(0, safeName.length() - 4);
                    if (parsedSubject != null && parsedMode != null) {
                        String suffix = "_" + parsedSubject + "_" + parsedMode;
                        if (stem.endsWith(suffix)) {
                            stem = stem.substring(0, stem.length() - suffix.length()) + "_" + nowMs + suffix;
                        } else {
                            stem = stem + "_" + nowMs;
                        }
                    } else {
                        stem = stem + "_" + nowMs;
                    }
                    safeName = stem + ".wav";
                    destFile = new File(queueDir, safeName);
                }
                File metaFile = new File(queueDir, safeName + ".meta");
                try (FileOutputStream mf = new FileOutputStream(metaFile)) {
                    StringBuilder metaOut = new StringBuilder();
                    metaOut.append(wallStartMs);
                    if (parsedSubject != null && parsedMode != null) {
                        metaOut.append("\n").append(parsedSubject).append("\n").append(parsedMode);
                    } else if (researchEnabled) {
                        metaOut.append("\n").append(researchSubject).append("\n").append(researchMode);
                    }
                    mf.write(metaOut.toString().getBytes(StandardCharsets.UTF_8));
                } catch (Exception ignored) {
                }
            }

            // Atomically publish .part -> .wav ONLY AFTER .meta is written and full bytes arrived,
            // so syncPendingQueueToServer() can never upload a half-written WAV without its .meta!
            if (destFile.exists()) destFile.delete();
            if (!partFile.renameTo(destFile)) {
                partFile.delete();
                log("ERROR renaming " + safeName + ".part");
                return;
            }

            // Echo the phone clock + research state so the pendant can correct drift & rotate on subject switch.
            sendJson(out, 200, "{\"ok\":true,\"saved\":\"" + safeName + "\",\"bytes\":" + received
                    + ",\"wall_start_ms\":" + wallStartMs
                    + ",\"epoch_ms\":" + System.currentTimeMillis()
                    + ",\"research\":" + researchEnabled
                    + ",\"subject\":\"" + researchSubject + "\""
                    + ",\"mode\":\"" + researchMode + "\""
                    + ",\"paused\":" + pendantPaused
                    + ",\"cmd_seq\":" + cmdSeq + "}");
            if (listener != null) {
                listener.onChunkReceived(safeName, received, wallStartMs);
            }
        } catch (Exception e) {
            log("Upload error: " + e.getMessage());
        }
    }

    public int countPendingWavs() {
        File[] files = queueDir.listFiles((dir, name) -> name.toLowerCase().endsWith(".wav"));
        return files == null ? 0 : files.length;
    }

    private static String readLine(InputStream in) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream(128);
        int b;
        while ((b = in.read()) != -1) {
            if (b == '\n') break;
            if (b != '\r') bos.write(b);
        }
        if (b == -1 && bos.size() == 0) return null;
        return bos.toString("UTF-8");
    }

    private static void sendJson(OutputStream out, int code, String body) throws IOException {
        byte[] payload = body.getBytes(StandardCharsets.UTF_8);
        String statusText = (code == 200) ? "OK" : (code == 405 ? "Method Not Allowed" : "Error");
        String header = "HTTP/1.1 " + code + " " + statusText + "\r\n" +
                "Content-Type: application/json; charset=utf-8\r\n" +
                "Content-Length: " + payload.length + "\r\n" +
                "Connection: close\r\n\r\n";
        out.write(header.getBytes(StandardCharsets.UTF_8));
        out.write(payload);
        out.flush();
    }

    private void log(String msg) {
        if (listener != null) {
            listener.onReceiverLog(msg);
        }
    }

    public static String getLocalIpAddress() {
        try {
            for (NetworkInterface intf : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!intf.isUp() || intf.isLoopback()) continue;
                for (InetAddress addr : Collections.list(intf.getInetAddresses())) {
                    if (!addr.isLoopbackAddress() && addr instanceof Inet4Address) {
                        return addr.getHostAddress();
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return "127.0.0.1";
    }
}
