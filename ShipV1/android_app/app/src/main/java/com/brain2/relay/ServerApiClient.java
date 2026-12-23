package com.brain2.relay;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * HTTP client for the Brain2 Phase 3 Server API:
 * - GET  /api/v1/status
 * - GET  /api/v1/review-queue
 * - POST /api/v1/correct
 * - GET  /api/v1/clip/<segment_id>
 * - POST /api/v1/ingest-chunk (multipart/form-data)
 */
public class ServerApiClient {
    public static class ReviewTurn {
        public String turnId;
        public String recordingId;
        public String sessionId;
        public String text;
        public String ownerLabel;
        public String spatialLabel;
        public String flagsText;
        public String spanText;
    }

    private String baseUrl;

    public ServerApiClient(String baseUrl) {
        setBaseUrl(baseUrl);
    }

    public void setBaseUrl(String url) {
        if (url == null || url.trim().isEmpty()) {
            this.baseUrl = "http://127.0.0.1:8765";
        } else {
            String trimmed = url.trim();
            if (trimmed.endsWith("/")) {
                trimmed = trimmed.substring(0, trimmed.length() - 1);
            }
            this.baseUrl = trimmed;
        }
    }

    public String getBaseUrl() {
        return baseUrl;
    }

    public String getClipUrl(String turnId) {
        return baseUrl + "/api/v1/clip/" + turnId;
    }

    public JSONObject fetchStatus() throws Exception {
        String body = httpGet(baseUrl + "/api/v1/status", 8000);
        return new JSONObject(body);
    }

    public List<ReviewTurn> fetchReviewQueue(int limit) throws Exception {
        String body = httpGet(baseUrl + "/api/v1/review-queue?grouped=true&limit=" + limit, 10000);
        JSONObject root = new JSONObject(body);
        JSONArray segments = root.optJSONArray("segments");
        List<ReviewTurn> list = new ArrayList<>();
        if (segments == null) return list;

        for (int i = 0; i < segments.length(); i++) {
            JSONObject g = segments.getJSONObject(i);
            ReviewTurn t = new ReviewTurn();
            t.turnId = g.optString("turn_id", "");
            t.recordingId = g.optString("recording_id", "");
            t.sessionId = g.optString("session_id", "");
            t.text = g.optString("text", "");

            JSONArray spans = g.optJSONArray("source_spans");
            if (spans != null && spans.length() > 0) {
                JSONObject first = spans.getJSONObject(0);
                JSONObject last = spans.getJSONObject(spans.length() - 1);
                long sMs = first.optLong("start_ms", 0);
                long eMs = last.optLong("end_ms", 0);
                t.spanText = String.format("%.1fs - %.1fs", sMs / 1000.0, eMs / 1000.0);
            } else {
                t.spanText = "";
            }

            JSONArray cands = g.optJSONArray("candidates");
            if (cands != null && cands.length() > 0) {
                JSONObject c0 = cands.getJSONObject(0);
                if (t.text.isEmpty()) {
                    t.text = c0.optString("text", "(no text)");
                }
                t.ownerLabel = c0.optString("owner_label", "uncertain");
                t.spatialLabel = c0.optString("spatial_wearer_label", t.ownerLabel);
                JSONArray flags = c0.optJSONArray("flags");
                if (flags != null && flags.length() > 0) {
                    StringBuilder sb = new StringBuilder();
                    for (int f = 0; f < flags.length(); f++) {
                        if (f > 0) sb.append(", ");
                        sb.append(flags.getString(f));
                    }
                    t.flagsText = sb.toString();
                } else {
                    t.flagsText = "needs_review";
                }
            }
            list.add(t);
        }
        return list;
    }

    public JSONObject submitCorrection(String segmentId, String label, String status) throws Exception {
        JSONObject payload = new JSONObject();
        payload.put("segment_id", segmentId);
        payload.put("candidate", "both");
        if (label != null) payload.put("label", label);
        if (status != null) payload.put("status", status);

        byte[] data = payload.toString().getBytes(StandardCharsets.UTF_8);
        HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/v1/correct").openConnection();
        conn.setConnectTimeout(8000);
        conn.setReadTimeout(10000);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        conn.setFixedLengthStreamingMode(data.length);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(data);
        }
        int code = conn.getResponseCode();
        String resp = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
        if (code != 200) {
            throw new IOException("Correction HTTP " + code + ": " + resp);
        }
        return new JSONObject(resp);
    }

    public JSONObject uploadChunkMultipart(File wavFile, File csvFile, long wallStartMs, boolean paid) throws Exception {
        String boundary = "----Brain2AndroidRelay" + System.currentTimeMillis();
        HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/v1/ingest-chunk").openConnection();
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(300000); // Allow up to 5 min for server VAD + Vertex + ECAPA
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);

        try (OutputStream out = conn.getOutputStream()) {
            writeFormField(out, boundary, "wall_start_ms", Long.toString(wallStartMs));
            writeFormField(out, boundary, "candidate", "both");
            writeFormField(out, boundary, "paid", paid ? "true" : "false");
            writeFormField(out, boundary, "async", "true");
            writeFormFile(out, boundary, "wav", wavFile.getName(), "audio/wav", wavFile);
            if (csvFile != null && csvFile.exists()) {
                writeFormFile(out, boundary, "csv", csvFile.getName(), "text/csv", csvFile);
            }
            out.write(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
        }

        int code = conn.getResponseCode();
        String resp = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
        if (code != 200) {
            String cleanErr = resp.contains("<html") ? ("Cloudflare/Server HTTP " + code) : resp;
            if (cleanErr.length() > 140) cleanErr = cleanErr.substring(0, 140) + "...";
            throw new IOException("HTTP " + code + ": " + cleanErr);
        }
        return new JSONObject(resp);
    }

    public JSONObject uploadResearchChunkMultipart(File wavFile, File csvFile, long wallStartMs, String subject, String mode) throws Exception {
        String boundary = "----Brain2Research" + System.currentTimeMillis();
        HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/v1/research-chunk").openConnection();
        conn.setConnectTimeout(15000);
        conn.setReadTimeout(120000);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);

        try (OutputStream out = conn.getOutputStream()) {
            writeFormField(out, boundary, "wall_start_ms", Long.toString(wallStartMs));
            writeFormField(out, boundary, "subject", subject != null ? subject : "unknown");
            writeFormField(out, boundary, "mode", mode != null ? mode : "test");
            writeFormField(out, boundary, "filename", wavFile.getName());
            writeFormFile(out, boundary, "wav", wavFile.getName(), "audio/wav", wavFile);
            if (csvFile != null && csvFile.exists()) {
                writeFormFile(out, boundary, "csv", csvFile.getName(), "text/csv", csvFile);
            }
            out.write(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
            out.flush();
        }

        int code = conn.getResponseCode();
        String resp = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
        if (code != 200) {
            String cleanErr = resp.contains("<html") ? ("Cloudflare/Server HTTP " + code) : resp;
            if (cleanErr.length() > 140) cleanErr = cleanErr.substring(0, 140) + "...";
            throw new IOException("HTTP " + code + ": " + cleanErr);
        }
        return new JSONObject(resp);
    }

    private static void writeFormField(OutputStream out, String boundary, String name, String value) throws IOException {
        String part = "--" + boundary + "\r\n" +
                "Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n" +
                value + "\r\n";
        out.write(part.getBytes(StandardCharsets.UTF_8));
    }

    private static void writeFormFile(OutputStream out, String boundary, String fieldName, String fileName, String mime, File file) throws IOException {
        String header = "--" + boundary + "\r\n" +
                "Content-Disposition: form-data; name=\"" + fieldName + "\"; filename=\"" + fileName + "\"\r\n" +
                "Content-Type: " + mime + "\r\n\r\n";
        out.write(header.getBytes(StandardCharsets.UTF_8));
        try (FileInputStream fis = new FileInputStream(file)) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = fis.read(buf)) > 0) {
                out.write(buf, 0, n);
            }
        }
        out.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    private static String httpGet(String urlStr, int timeoutMs) throws IOException {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        conn.setConnectTimeout(timeoutMs);
        conn.setReadTimeout(timeoutMs);
        conn.setRequestMethod("GET");
        int code = conn.getResponseCode();
        String resp = readStream(code >= 400 ? conn.getErrorStream() : conn.getInputStream());
        if (code != 200) {
            String cleanErr = (resp.contains("<html") || resp.contains("<!DOCTYPE"))
                    ? ("Tunnel/Server HTTP " + code + " (reconnecting, tap Refresh in 5s)")
                    : resp;
            if (cleanErr.length() > 140) cleanErr = cleanErr.substring(0, 140) + "...";
            throw new IOException(cleanErr);
        }
        return resp;
    }

    private static String readStream(InputStream is) throws IOException {
        if (is == null) return "";
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = is.read(buf)) != -1) {
            bos.write(buf, 0, n);
        }
        return bos.toString("UTF-8");
    }
}
