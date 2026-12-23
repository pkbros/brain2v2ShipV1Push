"""Brain2 v2 — 48 kHz TDoA 3D Spatial Audio Visualizer.

Connects to the ESP32-S3 over COM port (or runs in synthetic simulation mode)
and serves a 60 FPS Three.js 3D dashboard displaying real-time acoustic vectors,
TDoA flight time (us), elevation/azimuth angles, and owner/partner classification.

Usage:
    .venv\\Scripts\\python.exe tools\\visualize_3d_mic.py --port COM3
    .venv\\Scripts\\python.exe tools\\visualize_3d_mic.py --sim
"""

import argparse
import json
import math
import queue
import sys
import threading
import time
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

# Thread-safe telemetry state
telemetry_lock = threading.Lock()
latest_telemetry = {
    "t_ms": 0,
    "rms_front": 0.0,
    "rms_top": 0.0,
    "diff_db": 0.0,
    "lag_us": 0.0,
    "corr_conf": 0.0,
    "elev_deg": 0.0,
    "azim_deg": 0.0,
    "source_class": 0,  # 0=Silence, 1=Owner, 2=Front Partner, 3=Side Walker
    "class_name": "SILENCE",
    "connected": False,
    "mode": "INIT"
}

sse_subscribers = []
sse_lock = threading.Lock()

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Brain2 v2 — 48 kHz TDoA 3D Spatial Audio Visualizer</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background: #0a0c10;
      color: #e0e6ed;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", sans-serif;
      overflow: hidden;
      width: 100vw;
      height: 100vh;
    }
    #canvas-container { width: 100%; height: 100%; position: absolute; top: 0; left: 0; z-index: 1; }
    
    /* HUD Overlays */
    .hud {
      position: absolute;
      z-index: 10;
      pointer-events: none;
    }
    
    /* Header */
    #header {
      top: 20px;
      left: 24px;
      background: rgba(14, 18, 26, 0.82);
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 10px;
      padding: 14px 20px;
      backdrop-filter: blur(10px);
    }
    #header h1 {
      font-size: 16px;
      letter-spacing: 1.5px;
      font-weight: 700;
      color: #fff;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    #header .badge-status {
      display: inline-block;
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: #00ff88;
      box-shadow: 0 0 10px #00ff88;
    }
    #header .subtitle {
      font-size: 12px;
      color: #8899a6;
      margin-top: 4px;
      letter-spacing: 0.5px;
    }

    /* Classification Banner */
    #speaker-card {
      top: 20px;
      right: 24px;
      background: rgba(14, 18, 26, 0.88);
      border: 1px solid rgba(255, 255, 255, 0.1);
      border-radius: 12px;
      padding: 16px 24px;
      text-align: right;
      min-width: 240px;
      backdrop-filter: blur(12px);
      box-shadow: 0 10px 30px rgba(0,0,0,0.5);
    }
    #speaker-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 1.5px;
      color: #718290;
      margin-bottom: 4px;
    }
    #speaker-val {
      font-size: 20px;
      font-weight: 800;
      letter-spacing: 1px;
      color: #8899a6;
      transition: color 0.15s ease, text-shadow 0.15s ease;
    }

    /* Telemetry Panel */
    #telemetry {
      bottom: 24px;
      left: 24px;
      background: rgba(14, 18, 26, 0.86);
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 12px;
      padding: 18px 22px;
      width: 340px;
      backdrop-filter: blur(12px);
      box-shadow: 0 10px 30px rgba(0,0,0,0.4);
    }
    .metric-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
    }
    .metric-label {
      font-size: 12px;
      color: #8d9ba8;
      font-weight: 500;
    }
    .metric-val {
      font-family: "SF Mono", "Consolas", monospace;
      font-size: 13px;
      font-weight: 700;
      color: #fff;
    }
    
    /* Lag Slider Gauge */
    .gauge-bar-bg {
      position: relative;
      width: 100%;
      height: 6px;
      background: rgba(255, 255, 255, 0.1);
      border-radius: 3px;
      margin-top: 4px;
      overflow: visible;
    }
    .gauge-center {
      position: absolute;
      left: 50%;
      top: -2px;
      width: 2px;
      height: 10px;
      background: #718290;
    }
    .gauge-pointer {
      position: absolute;
      top: -4px;
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: #00e5ff;
      box-shadow: 0 0 12px #00e5ff;
      transform: translateX(-50%);
      transition: left 0.08s ease-out;
    }

    /* VU Meters */
    #vu-panel {
      bottom: 24px;
      right: 24px;
      background: rgba(14, 18, 26, 0.86);
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 12px;
      padding: 18px 22px;
      width: 280px;
      backdrop-filter: blur(12px);
    }
    .vu-row { margin-bottom: 10px; }
    .vu-header { display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 4px; color: #8899a6; }
    .vu-bar-bg { width: 100%; height: 8px; background: rgba(255,255,255,0.08); border-radius: 4px; overflow: hidden; }
    .vu-bar-fill { height: 100%; width: 0%; border-radius: 4px; transition: width 0.06s ease-out; }
    .vu-top { background: linear-gradient(90deg, #00c853, #00ff88); }
    .vu-front { background: linear-gradient(90deg, #0091ea, #00e5ff); }

    /* Legend */
    #legend {
      top: 90px;
      left: 24px;
      background: rgba(14, 18, 26, 0.7);
      border: 1px solid rgba(255, 255, 255, 0.05);
      border-radius: 8px;
      padding: 10px 14px;
      font-size: 11px;
    }
    .legend-item { display: flex; align-items: center; gap: 8px; margin-bottom: 5px; }
    .legend-dot { width: 8px; height: 8px; border-radius: 50%; }
  </style>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
</head>
<body>
  <div id="canvas-container"></div>

  <!-- Header -->
  <div class="hud" id="header">
    <h1><span class="badge-status" id="badge-status"></span> BRAIN2 v2 SPATIAL SENSING</h1>
    <div class="subtitle" id="sub-mode">48 kHz TDoA Vertical Array • Baseline d=2.3 cm</div>
  </div>

  <!-- Legend -->
  <div class="hud" id="legend">
    <div class="legend-item"><span class="legend-dot" style="background:#00ff88; box-shadow:0 0 6px #00ff88;"></span> Owner (Top Mouth Proximity, &tau; &gt; 0)</div>
    <div class="legend-item"><span class="legend-dot" style="background:#00b0ff; box-shadow:0 0 6px #00b0ff;"></span> Front Partner (Horizontal Baffle, &Delta;dB &lt; 0)</div>
    <div class="legend-item"><span class="legend-dot" style="background:#ffb300; box-shadow:0 0 6px #ffb300;"></span> Side Walker (Grazing Angle, &Delta;dB &approx; 0, &tau; &approx; 0)</div>
  </div>

  <!-- Active Classification Badge -->
  <div class="hud" id="speaker-card">
    <div id="speaker-label">Acoustic Classification</div>
    <div id="speaker-val">SILENCE</div>
  </div>

  <!-- Telemetry Metrics -->
  <div class="hud" id="telemetry">
    <div class="metric-row">
      <span class="metric-label">TDoA Flight Delay (&tau;)</span>
      <span class="metric-val" id="val-lag">+0.00 &mu;s</span>
    </div>
    <div class="gauge-bar-bg">
      <div class="gauge-center"></div>
      <div class="gauge-pointer" id="lag-pointer" style="left: 50%;"></div>
    </div>
    <div style="display:flex; justify-content:space-between; font-size:9px; color:#556677; margin-top:4px;">
      <span>-67 &mu;s (Front)</span>
      <span>0 &mu;s</span>
      <span>+67 &mu;s (Top)</span>
    </div>

    <div class="metric-row" style="margin-top: 14px;">
      <span class="metric-label">Elevation Angle (&phi;)</span>
      <span class="metric-val" id="val-elev">+0.0&deg;</span>
    </div>

    <div class="metric-row">
      <span class="metric-label">Loudness Delta (&Delta;dB)</span>
      <span class="metric-val" id="val-diff">+0.00 dB</span>
    </div>

    <div class="metric-row">
      <span class="metric-label">Correlation Confidence</span>
      <span class="metric-val" id="val-conf">0.00</span>
    </div>
  </div>

  <!-- VU Meters -->
  <div class="hud" id="vu-panel">
    <div class="vu-row">
      <div class="vu-header">
        <span>TOP MIC (Owner)</span>
        <span id="vu-top-val">0.0000</span>
      </div>
      <div class="vu-bar-bg"><div class="vu-bar-fill vu-top" id="vu-top-bar"></div></div>
    </div>
    <div class="vu-row" style="margin-bottom:0;">
      <div class="vu-header">
        <span>FRONT MIC (World)</span>
        <span id="vu-front-val">0.0000</span>
      </div>
      <div class="vu-bar-bg"><div class="vu-bar-fill vu-front" id="vu-front-bar"></div></div>
    </div>
  </div>

  <script>
    // --- 1. Scene, Camera, Renderer ---
    const container = document.getElementById('canvas-container');
    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x0a0c10, 0.015);

    const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 100);
    camera.position.set(16, 14, 26);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.2;
    container.appendChild(renderer.domElement);

    const controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.05;
    controls.target.set(0, 4, 0);

    // --- 2. Lights & Grid ---
    const ambientLight = new THREE.AmbientLight(0xffffff, 0.6);
    scene.add(ambientLight);

    const dirLight = new THREE.DirectionalLight(0xffffff, 0.9);
    dirLight.position.set(15, 30, 20);
    scene.add(dirLight);

    const grid = new THREE.GridHelper(40, 40, 0x1f2937, 0x111827);
    grid.position.y = -6;
    scene.add(grid);

    // --- 3. Pendant Geometry (Scale: 1 unit = 1 cm) ---
    // Pendant size: 4.5 cm wide (X), 4.5 cm high (Y), 1.8 cm deep (Z)
    const pendantGroup = new THREE.Group();
    scene.add(pendantGroup);

    // Chassis
    const boxGeo = new THREE.BoxGeometry(4.5, 4.5, 1.8);
    const boxMat = new THREE.MeshStandardMaterial({
      color: 0x1b2028,
      metalness: 0.85,
      roughness: 0.25,
      wireframe: false
    });
    const pendantBox = new THREE.Mesh(boxGeo, boxMat);
    pendantGroup.add(pendantBox);

    // Wireframe edge highlight
    const edgeGeo = new THREE.EdgesGeometry(boxGeo);
    const edgeMat = new THREE.LineBasicMaterial({ color: 0x374151, linewidth: 1 });
    pendantGroup.add(new THREE.LineSegments(edgeGeo, edgeMat));

    // Mic 1: Front Port (+Z face: x=0, y=0, z=+0.9 cm)
    const portGeo = new THREE.CylinderGeometry(0.35, 0.35, 0.2, 24);
    const frontPortMat = new THREE.MeshStandardMaterial({ color: 0x00b0ff, emissive: 0x00b0ff, emissiveIntensity: 0.8 });
    const frontPort = new THREE.Mesh(portGeo, frontPortMat);
    frontPort.rotation.x = Math.PI / 2;
    frontPort.position.set(0, 0, 0.95);
    pendantGroup.add(frontPort);

    // Mic 2: Top Port (+Y face: x=0, y=+2.25 cm, z=0)
    const topPortMat = new THREE.MeshStandardMaterial({ color: 0x00ff88, emissive: 0x00ff88, emissiveIntensity: 0.8 });
    const topPort = new THREE.Mesh(portGeo, topPortMat);
    topPort.position.set(0, 2.3, 0);
    pendantGroup.add(topPort);

    // Dotted Baseline linking both ports (d = 2.3 cm)
    const lineMat = new THREE.LineDashedMaterial({ color: 0x9ca3af, dashSize: 0.2, gapSize: 0.1 });
    const lineGeo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(0, 0, 0.95),
      new THREE.Vector3(0, 2.3, 0)
    ]);
    const baselineLine = new THREE.Line(lineGeo, lineMat);
    baselineLine.computeLineDistances();
    pendantGroup.add(baselineLine);

    // Anatomical context: Wearer's Chest Silhouette (behind pendant)
    const torsoGeo = new THREE.CylinderGeometry(5.5, 7.5, 12, 32, 1, false, 0, Math.PI);
    const torsoMat = new THREE.MeshStandardMaterial({
      color: 0x111827,
      transparent: true,
      opacity: 0.35,
      roughness: 0.8,
      side: THREE.DoubleSide
    });
    const torso = new THREE.Mesh(torsoGeo, torsoMat);
    torso.position.set(0, 1.5, -2.5);
    torso.rotation.y = Math.PI;
    scene.add(torso);

    // Owner Mouth Target Sphere (~15 cm above pendant)
    const mouthGeo = new THREE.SphereGeometry(0.8, 16, 16);
    const mouthMat = new THREE.MeshBasicMaterial({ color: 0x00ff88, wireframe: true });
    const mouthMarker = new THREE.Mesh(mouthGeo, mouthMat);
    mouthMarker.position.set(0, 15, 2.5);
    scene.add(mouthMarker);

    // --- 4. Dynamic 3D Acoustic Ray & Aura ---
    const rayGroup = new THREE.Group();
    scene.add(rayGroup);

    // 3D Direction Vector Cylinder
    const rayCylGeo = new THREE.CylinderGeometry(0.12, 0.12, 1, 16);
    rayCylGeo.translate(0, 0.5, 0);
    rayCylGeo.rotateX(Math.PI / 2);
    const rayMat = new THREE.MeshBasicMaterial({
      color: 0x00ff88,
      transparent: true,
      opacity: 0.85
    });
    const rayMesh = new THREE.Mesh(rayCylGeo, rayMat);
    rayGroup.add(rayMesh);

    // Sound Aura (glowing sphere at tip)
    const auraGeo = new THREE.SphereGeometry(1.2, 32, 32);
    const auraMat = new THREE.MeshBasicMaterial({
      color: 0x00ff88,
      transparent: true,
      opacity: 0.5,
      wireframe: true
    });
    const auraMesh = new THREE.Mesh(auraGeo, auraMat);
    rayGroup.add(auraMesh);

    // --- 5. Exponential Smoothing State ---
    let curTarget = new THREE.Vector3(0, 15, 2.5);
    let targetVec = new THREE.Vector3(0, 15, 2.5);
    let targetColor = new THREE.Color(0x00ff88);
    let curColor = new THREE.Color(0x00ff88);
    let curAuraScale = 1.0;
    let targetAuraScale = 1.0;

    // --- 6. Telemetry Event Stream ---
    const sse = new EventSource('/events');

    sse.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        updateUI(data);
      } catch (err) {
        console.error("SSE parse error", err);
      }
    };

    function updateUI(d) {
      // HUD Texts
      document.getElementById('val-lag').innerText = (d.lag_us >= 0 ? '+' : '') + d.lag_us.toFixed(2) + ' \u03bcs';
      document.getElementById('val-elev').innerText = (d.elev_deg >= 0 ? '+' : '') + d.elev_deg.toFixed(1) + '\u00b0';
      document.getElementById('val-diff').innerText = (d.diff_db >= 0 ? '+' : '') + d.diff_db.toFixed(2) + ' dB';
      document.getElementById('val-conf').innerText = d.corr_conf.toFixed(2);

      // Lag Slider Gauge (-67 to +67 us -> 0% to 100%)
      const clampedLag = Math.max(-67.06, Math.min(67.06, d.lag_us));
      const lagPct = ((clampedLag + 67.06) / 134.12) * 100;
      document.getElementById('lag-pointer').style.left = lagPct.toFixed(1) + '%';

      // VU Meters (RMS scaled 0.00 to 0.06 -> 0% to 100%)
      const vuTopPct = Math.min(100, (d.rms_top / 0.05) * 100);
      const vuFrontPct = Math.min(100, (d.rms_front / 0.05) * 100);
      document.getElementById('vu-top-bar').style.width = vuTopPct.toFixed(1) + '%';
      document.getElementById('vu-front-bar').style.width = vuFrontPct.toFixed(1) + '%';
      document.getElementById('vu-top-val').innerText = d.rms_top.toFixed(4);
      document.getElementById('vu-front-val').innerText = d.rms_front.toFixed(4);

      // Classification Badge
      const speakerEl = document.getElementById('speaker-val');
      let col = '#718290';
      let hexCol = 0x718290;
      let len = 12.0;

      if (d.source_class === 1) {
        // OWNER SPEAKING
        speakerEl.innerText = "OWNER (TOP MOUTH)";
        col = "#00ff88";
        hexCol = 0x00ff88;
        // Direction vector points upward toward mouth (Y=15, Z=2.5)
        targetVec.set(0, 15, 2.5);
        targetAuraScale = 1.0 + Math.min(2.5, d.rms_top * 40.0);
      } else if (d.source_class === 2) {
        // FRONT PARTNER
        speakerEl.innerText = "FRONT PARTNER";
        col = "#00b0ff";
        hexCol = 0x00b0ff;
        // Direction vector points forward (+Z) with slight elevation
        const phi = (d.elev_deg * Math.PI) / 180.0;
        targetVec.set(0, Math.sin(phi) * 16.0, Math.cos(phi) * 16.0);
        targetAuraScale = 1.0 + Math.min(2.5, d.rms_front * 40.0);
      } else if (d.source_class === 3) {
        // SIDE-BY-SIDE WALKER
        speakerEl.innerText = "SIDE WALKER";
        col = "#ffb300";
        hexCol = 0xffb300;
        // Direction vector points to the side (+X)
        targetVec.set(14, 2.0, 4.0);
        targetAuraScale = 1.0 + Math.min(2.5, d.rms_front * 40.0);
      } else {
        // SILENCE / NOISE
        speakerEl.innerText = "ROOM SILENCE";
        col = "#556677";
        hexCol = 0x334155;
        targetVec.set(0, 3, 5);
        targetAuraScale = 0.4;
      }

      speakerEl.style.color = col;
      speakerEl.style.textShadow = "0 0 16px " + col;
      targetColor.setHex(hexCol);
    }

    // --- 7. Animation Loop (60 FPS) ---
    function animate() {
      requestAnimationFrame(animate);

      // Smooth EMA interpolation
      curTarget.lerp(targetVec, 0.18);
      curColor.lerp(targetColor, 0.18);
      curAuraScale += 0.18 * (targetAuraScale - curAuraScale);

      // Update 3D Ray
      const rayLen = curTarget.length();
      rayMesh.scale.set(1, 1, rayLen);
      rayMesh.lookAt(curTarget);
      rayMat.color.copy(curColor);

      // Update Aura
      auraMesh.position.copy(curTarget);
      auraMesh.scale.set(curAuraScale, curAuraScale, curAuraScale);
      auraMat.color.copy(curColor);

      controls.update();
      renderer.render(scene, camera);
    }
    animate();

    // Resize Handler
    window.addEventListener('resize', () => {
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    });
  </script>
</body>
</html>
"""


class VisualizerHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress standard HTTP request logging

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))
        elif self.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            q = queue.Queue(maxsize=100)
            with sse_lock:
                sse_subscribers.append(q)

            try:
                while True:
                    try:
                        msg = q.get(timeout=1.0)
                        self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        # Keep-alive heartbeat
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
            except (ConnectionResetError, BrokenPipeError):
                pass
            finally:
                with sse_lock:
                    if q in sse_subscribers:
                        sse_subscribers.remove(q)
        else:
            self.send_response(404)
            self.end_headers()


def broadcast_telemetry(data):
    msg = json.dumps(data)
    with sse_lock:
        dead = []
        for q in sse_subscribers:
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


def run_serial_reader(port, baud):
    import serial
    print(f"[Serial] Connecting to {port} @ {baud}...")
    try:
        ser = serial.Serial(port, baud, timeout=1)
        print(f"[Serial] Connected to {port} successfully!")
    except Exception as e:
        print(f"[Serial] ERROR: Cannot open {port}: {e}")
        print("[Serial] Switching to SIMULATION mode so visualizer can run.")
        run_simulator()
        return

    while True:
        try:
            line = ser.readline().decode("utf-8", "replace").strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(",")
            if len(parts) >= 9 and parts[0].strip().lstrip("-").isdigit():
                t_ms = int(parts[0])
                rf = float(parts[1])
                rt = float(parts[2])
                diff_db = float(parts[3])
                lag_us = float(parts[4])
                conf = float(parts[5])
                elev = float(parts[6])
                azim = float(parts[7])
                s_class = int(parts[8])

                class_names = {0: "SILENCE", 1: "OWNER", 2: "FRONT", 3: "SIDE"}
                c_name = class_names.get(s_class, "SILENCE")

                data = {
                    "t_ms": t_ms,
                    "rms_front": rf,
                    "rms_top": rt,
                    "diff_db": diff_db,
                    "lag_us": lag_us,
                    "corr_conf": conf,
                    "elev_deg": elev,
                    "azim_deg": azim,
                    "source_class": s_class,
                    "class_name": c_name,
                    "connected": True,
                    "mode": "SERIAL"
                }
                with telemetry_lock:
                    latest_telemetry.update(data)
                broadcast_telemetry(data)
        except Exception as e:
            time.sleep(0.05)


def run_simulator():
    """Generates realistic spatial audio telemetry across Owner, Front Partner, and Side Walker."""
    print("[Simulator] Running synthetic spatial audio cycles (Owner -> Front -> Side -> Silence)...")
    t0 = time.time()
    while True:
        elapsed = (time.time() - t0) % 24.0  # 24 s repeating cycle

        if elapsed < 4.0:
            # 1. Silence
            rf = 0.0012 + 0.0003 * math.sin(elapsed * 5)
            rt = 0.0011 + 0.0003 * math.cos(elapsed * 5)
            diff_db = 0.2
            lag_us = 1.5 * math.sin(elapsed)
            conf = 0.22
            elev = 1.0
            azim = 0.0
            s_class = 0
            c_name = "SILENCE"
        elif elapsed < 10.0:
            # 2. Owner speaks from above (Top mic leads by ~58 us, +10 dB)
            voice_mod = 0.7 + 0.3 * math.sin((elapsed - 4.0) * 8.0)
            rt = 0.042 * voice_mod
            rf = 0.012 * voice_mod
            diff_db = 20.0 * math.log10(rt / rf)
            lag_us = 58.0 + 3.0 * math.sin(elapsed * 4)
            conf = 0.88 + 0.05 * math.cos(elapsed * 3)
            elev = 60.0 + 4.0 * math.sin(elapsed * 2)
            azim = 0.0
            s_class = 1
            c_name = "OWNER"
        elif elapsed < 12.0:
            # 3. Inter-speaker pause
            rf = 0.0015
            rt = 0.0014
            diff_db = -0.5
            lag_us = 0.0
            conf = 0.25
            elev = 0.0
            azim = 0.0
            s_class = 0
            c_name = "SILENCE"
        elif elapsed < 18.0:
            # 4. Front Partner speaks (Front mic louder, lag -35 us)
            voice_mod = 0.65 + 0.35 * math.sin((elapsed - 12.0) * 7.0)
            rf = 0.028 * voice_mod
            rt = 0.016 * voice_mod
            diff_db = 20.0 * math.log10(rt / rf)
            lag_us = -36.0 + 4.0 * math.cos(elapsed * 3)
            conf = 0.82
            elev = -5.0 + 3.0 * math.sin(elapsed * 2)
            azim = 0.0
            s_class = 2
            c_name = "FRONT"
        elif elapsed < 19.5:
            # 5. Brief pause
            rf = 0.0015
            rt = 0.0014
            diff_db = 0.0
            lag_us = 0.0
            conf = 0.2
            elev = 0.0
            azim = 0.0
            s_class = 0
            c_name = "SILENCE"
        else:
            # 6. Side Walker speaks (grazing angle: lag ~ 0, diff_db ~ 0)
            voice_mod = 0.6 + 0.4 * math.sin((elapsed - 19.5) * 6.0)
            rf = 0.022 * voice_mod
            rt = 0.021 * voice_mod
            diff_db = 20.0 * math.log10(rt / rf)
            lag_us = 3.0 * math.sin(elapsed * 2)
            conf = 0.78
            elev = 2.0
            azim = 70.0
            s_class = 3
            c_name = "SIDE"

        data = {
            "t_ms": int((time.time() - t0) * 1000),
            "rms_front": rf,
            "rms_top": rt,
            "diff_db": diff_db,
            "lag_us": lag_us,
            "corr_conf": conf,
            "elev_deg": elev,
            "azim_deg": azim,
            "source_class": s_class,
            "class_name": c_name,
            "connected": True,
            "mode": "SIMULATION"
        }
        with telemetry_lock:
            latest_telemetry.update(data)
        broadcast_telemetry(data)
        time.sleep(0.05)  # 20 Hz updates


def main():
    parser = argparse.ArgumentParser(description="3D Real-Time Spatial Audio Visualizer")
    parser.add_argument("--port", default="COM3", help="Serial port (default COM3)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default 115200)")
    parser.add_argument("--webport", type=int, default=8080, help="Web server port (default 8080)")
    parser.add_argument("--sim", action="store_true", help="Force synthetic simulation mode without hardware")
    args = parser.parse_args()

    # Start Web Server
    server = HTTPServer(("127.0.0.1", args.webport), VisualizerHandler)
    web_thread = threading.Thread(target=server.serve_forever, daemon=True)
    web_thread.start()
    print("=" * 64)
    print(f"BRAIN2 v2 — 48 kHz TDoA 3D SPATIAL VISUALIZER")
    print(f"Dashboard available at: http://localhost:{args.webport}")
    print("=" * 64)

    # Launch browser automatically
    webbrowser.open(f"http://localhost:{args.webport}")

    # Start Reader or Simulator
    if args.sim:
        run_simulator()
    else:
        try:
            import serial
            reader_thread = threading.Thread(target=run_serial_reader, args=(args.port, args.baud), daemon=True)
            reader_thread.start()
        except ImportError:
            print("[Warning] pyserial not found. Switching to SIMULATION mode.")
            run_simulator()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping visualizer...")
        server.shutdown()


if __name__ == "__main__":
    main()
