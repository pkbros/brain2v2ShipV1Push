package com.brain2.relay;

import android.annotation.SuppressLint;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothGatt;
import android.bluetooth.BluetoothGattCallback;
import android.bluetooth.BluetoothGattCharacteristic;
import android.bluetooth.BluetoothGattDescriptor;
import android.bluetooth.BluetoothGattService;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothProfile;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

/**
 * Continuous BLE client that connects to "Brain2_Pendant", requests MTU 517,
 * subscribes to the file stream characteristic, receives closed .csv and .wav
 * session files into pending_chunks/, stamps phone wall_start_ms, and sends
 * "ACK:<filename>\n" back so the pendant deletes the offloaded file from SD.
 */
@SuppressLint("MissingPermission")
public class BlePendantClient {
    public static final UUID SERVICE_UUID = UUID.fromString("6e400001-b5a3-f393-e0a9-e50e24dcca9e");
    public static final UUID CHAR_UUID_RX = UUID.fromString("6e400002-b5a3-f393-e0a9-e50e24dcca9e");
    public static final UUID CHAR_UUID_TX = UUID.fromString("6e400003-b5a3-f393-e0a9-e50e24dcca9e");
    public static final UUID CCCD_UUID    = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");

    public interface Listener {
        void onBleStatusChanged(String status);
        void onBleFileProgress(String filename, long receivedBytes, long totalBytes);
        void onBleFileCompleted(String filename, long bytes, long wallStartMs);
    }

    private final Context context;
    private final File queueDir;
    private final Listener listener;
    private final Handler handler = new Handler(Looper.getMainLooper());

    private BluetoothAdapter adapter;
    private BluetoothLeScanner scanner;
    private BluetoothGatt gatt;
    private BluetoothGattCharacteristic rxChar;
    private boolean scanning = false;
    private boolean connected = false;

    // File receive state
    private String currentFileName = null;
    private long expectedBytes = 0;
    private long receivedBytes = 0;
    private FileOutputStream currentFos = null;
    private File currentTempFile = null;
    private long lastProgressUiMs = 0;

    public BlePendantClient(Context context, File queueDir, Listener listener) {
        this.context = context.getApplicationContext();
        this.queueDir = queueDir;
        this.listener = listener;
        BluetoothManager bm = (BluetoothManager) this.context.getSystemService(Context.BLUETOOTH_SERVICE);
        if (bm != null) {
            this.adapter = bm.getAdapter();
        }
    }

    public void startScanAndConnect() {
        if (adapter == null || !adapter.isEnabled()) {
            notifyStatus("Bluetooth is OFF — please turn Bluetooth on");
            return;
        }
        if (connected && gatt != null) {
            writeTextCommand("READY\n");
            notifyStatus("Connected to Brain2_Pendant (ready)");
            return;
        }
        if (scanning) return;

        scanner = adapter.getBluetoothLeScanner();
        if (scanner == null) {
            notifyStatus("BLE scanner unavailable");
            return;
        }

        scanning = true;
        notifyStatus("Scanning for Brain2_Pendant over BLE...");
        ScanFilter filter = new ScanFilter.Builder()
                .setServiceUuid(new ParcelUuid(SERVICE_UUID))
                .build();
        ScanSettings settings = new ScanSettings.Builder()
                .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
                .build();
        try {
            scanner.startScan(Collections.singletonList(filter), settings, scanCallback);
        } catch (Exception e) {
            scanning = false;
            notifyStatus("BLE scan error: " + e.getMessage());
        }

        // Stop scan after 15 s if not found, then retry periodically
        handler.postDelayed(() -> {
            if (scanning && !connected) {
                stopScan();
                notifyStatus("Brain2_Pendant not found yet (tap Connect BLE to retry)");
            }
        }, 15000);
    }

    public void stopScan() {
        if (scanning && scanner != null) {
            try {
                scanner.stopScan(scanCallback);
            } catch (Exception ignored) {
            }
        }
        scanning = false;
    }

    public void close() {
        stopScan();
        closeCurrentFileQuietly();
        if (gatt != null) {
            try {
                gatt.close();
            } catch (Exception ignored) {
            }
            gatt = null;
        }
        connected = false;
    }

    private final ScanCallback scanCallback = new ScanCallback() {
        @Override
        public void onScanResult(int callbackType, ScanResult result) {
            BluetoothDevice device = result.getDevice();
            if (device == null) return;
            stopScan();
            notifyStatus("Found " + (device.getName() != null ? device.getName() : device.getAddress()) + " — connecting...");
            gatt = device.connectGatt(context, false, gattCallback, BluetoothDevice.TRANSPORT_LE);
        }

        @Override
        public void onBatchScanResults(List<ScanResult> results) {
            if (!results.isEmpty()) {
                onScanResult(0, results.get(0));
            }
        }

        @Override
        public void onScanFailed(int errorCode) {
            scanning = false;
            notifyStatus("BLE scan failed (code " + errorCode + ")");
        }
    };

    private final BluetoothGattCallback gattCallback = new BluetoothGattCallback() {
        @Override
        public void onConnectionStateChange(BluetoothGatt g, int status, int newState) {
            if (newState == BluetoothProfile.STATE_CONNECTED) {
                connected = true;
                notifyStatus("BLE connected — negotiating high-speed MTU...");
                g.requestConnectionPriority(BluetoothGatt.CONNECTION_PRIORITY_HIGH);
                g.requestMtu(517);
            } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
                connected = false;
                rxChar = null;
                closeCurrentFileQuietly();
                notifyStatus("BLE disconnected — auto-reconnecting in 3s...");
                if (gatt != null) {
                    try { gatt.close(); } catch (Exception ignored) {}
                    gatt = null;
                }
                handler.postDelayed(BlePendantClient.this::startScanAndConnect, 3000);
            }
        }

        @Override
        public void onMtuChanged(BluetoothGatt g, int mtu, int status) {
            if (status == BluetoothGatt.GATT_SUCCESS && mtu > 23) {
                negotiatedMtu = mtu;
            }
            g.discoverServices();
        }

        @Override
        public void onServicesDiscovered(BluetoothGatt g, int status) {
            if (status != BluetoothGatt.GATT_SUCCESS) {
                notifyStatus("BLE service discovery failed (" + status + ")");
                return;
            }
            BluetoothGattService service = g.getService(SERVICE_UUID);
            if (service == null) {
                notifyStatus("Brain2 BLE service not found on device");
                return;
            }
            BluetoothGattCharacteristic txChar = service.getCharacteristic(CHAR_UUID_TX);
            rxChar = service.getCharacteristic(CHAR_UUID_RX);
            if (txChar == null || rxChar == null) {
                notifyStatus("BLE characteristics missing");
                return;
            }

            g.setCharacteristicNotification(txChar, true);
            BluetoothGattDescriptor cccd = txChar.getDescriptor(CCCD_UUID);
            if (cccd != null) {
                cccd.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
                g.writeDescriptor(cccd);
            } else {
                sendReadyHandshake();
            }
        }

        @Override
        public void onDescriptorWrite(BluetoothGatt g, BluetoothGattDescriptor descriptor, int status) {
            sendReadyHandshake();
        }

        @Override
        public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic characteristic) {
            if (CHAR_UUID_TX.equals(characteristic.getUuid())) {
                byte[] data = characteristic.getValue();
                if (data != null && data.length > 0) {
                    handleIncomingPacket(data);
                }
            }
        }
    };

    private int negotiatedMtu = 23;

    private void sendReadyHandshake() {
        notifyStatus("BLE Connected & Synced Clock — listening for pendant chunks");
        // TIME:<epoch_ms>:<mtu> — the pendant uses the MTU to size its packets so
        // it can never send a notification the link refuses.
        handler.postDelayed(() -> writeTextCommand(
                "TIME:" + System.currentTimeMillis() + ":" + negotiatedMtu + "\n"), 200);
    }

    private synchronized void handleIncomingPacket(byte[] data) {
        try {
            // Check for control packets ("START:<name>:<size>\n" or "END:<name>:<size>\n")
            if (data.length < 96 && data[data.length - 1] == '\n') {
                String txt = new String(data, StandardCharsets.UTF_8).trim();
                if (txt.startsWith("START:")) {
                    String[] parts = txt.split(":");
                    if (parts.length >= 3) {
                        closeCurrentFileQuietly();
                        currentFileName = new File(parts[1]).getName().replaceAll("[^a-zA-Z0-9._-]", "_");
                        expectedBytes = Long.parseLong(parts[2]);
                        receivedBytes = 0;
                        currentTempFile = new File(queueDir, currentFileName + ".part");
                        currentFos = new FileOutputStream(currentTempFile);
                        notifyStatus("BLE receiving " + currentFileName + " (" + (expectedBytes / 1024) + " KB)...");
                        return;
                    }
                } else if (txt.startsWith("END:")) {
                    finishCurrentFile();
                    return;
                }
            }

            if (currentFos != null) {
                currentFos.write(data);
                receivedBytes += data.length;
                long now = System.currentTimeMillis();
                if (now - lastProgressUiMs > 400) {
                    lastProgressUiMs = now;
                    if (listener != null) {
                        listener.onBleFileProgress(currentFileName, receivedBytes, expectedBytes);
                    }
                }
                if (expectedBytes > 0 && receivedBytes >= expectedBytes) {
                    finishCurrentFile();
                }
            }
        } catch (Exception e) {
            notifyStatus("BLE stream error: " + e.getMessage());
            closeCurrentFileQuietly();
        }
    }

    private synchronized void finishCurrentFile() {
        if (currentFos == null || currentFileName == null) return;
        try {
            currentFos.flush();
            currentFos.close();
        } catch (Exception ignored) {
        }
        currentFos = null;

        File finalFile = new File(queueDir, currentFileName);
        if (finalFile.exists()) finalFile.delete();
        if (currentTempFile != null) {
            currentTempFile.renameTo(finalFile);
        }

        long nowMs = System.currentTimeMillis();
        long wallStartMs = nowMs;
        if (currentFileName.toLowerCase().endsWith(".wav") && receivedBytes > 44) {
            // Check if filename already carries the synced phone epoch: REC_<seq>_<epoch_ms>.wav
            long parsedEpoch = 0;
            try {
                String base = currentFileName.substring(0, currentFileName.length() - 4);
                int lastUnderscore = base.lastIndexOf('_');
                if (lastUnderscore > 0) {
                    long candidateTs = Long.parseLong(base.substring(lastUnderscore + 1));
                    if (candidateTs > 1700000000000L) {
                        parsedEpoch = candidateTs;
                    }
                }
            } catch (Exception ignored) {
            }
            if (parsedEpoch > 0) {
                wallStartMs = parsedEpoch;
            } else {
                long estDurationMs = (receivedBytes - 44) / 192;
                if (estDurationMs > 0 && estDurationMs < 7200000L) {
                    wallStartMs = nowMs - estDurationMs;
                }
            }
            File metaFile = new File(queueDir, currentFileName + ".meta");
            try (FileOutputStream mf = new FileOutputStream(metaFile)) {
                mf.write(Long.toString(wallStartMs).getBytes(StandardCharsets.UTF_8));
            } catch (Exception ignored) {
            }
        }

        final String doneName = currentFileName;
        final long doneBytes = receivedBytes;
        final long doneWall = wallStartMs;
        currentFileName = null;
        currentTempFile = null;

        // Send ACK:<filename> to pendant so it deletes the file from SD and starts next
        writeTextCommand("ACK:" + doneName + "\n");
        notifyStatus("BLE received " + doneName + " (" + (doneBytes / 1024) + " KB)");
        if (listener != null) {
            listener.onBleFileCompleted(doneName, doneBytes, doneWall);
        }
    }

    private synchronized void closeCurrentFileQuietly() {
        if (currentFos != null) {
            try { currentFos.close(); } catch (Exception ignored) {}
            currentFos = null;
        }
        if (currentTempFile != null && currentTempFile.exists()) {
            currentTempFile.delete();
        }
        currentTempFile = null;
        currentFileName = null;
    }

    private void writeTextCommand(String cmd) {
        if (gatt == null || rxChar == null || !connected) return;
        try {
            rxChar.setValue(cmd.getBytes(StandardCharsets.UTF_8));
            rxChar.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
            gatt.writeCharacteristic(rxChar);
        } catch (Exception ignored) {
        }
    }

    private void notifyStatus(String msg) {
        if (listener != null) {
            listener.onBleStatusChanged(msg);
        }
    }
}
