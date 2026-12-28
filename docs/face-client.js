import { renderFaceOverlay } from "./overlay-renderer.js";

const DEFAULT_API_BASE = "https://auth-api.example.internal";

function normalizeApiBase(raw) {
  if (!raw || typeof raw !== "string") return null;
  try {
    const parsed = new URL(raw.trim());
    const isLocalHttp =
      parsed.protocol === "http:" &&
      (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1");
    if (parsed.protocol !== "https:" && !isLocalHttp) return null;
    return parsed.origin + parsed.pathname.replace(/\/+$/, "");
  } catch {
    return null;
  }
}

function resolveApiBase() {
  const globalOverride = normalizeApiBase(window.FACE_AUTH_API_BASE);
  if (globalOverride) return globalOverride;

  const metaTag = document.querySelector('meta[name="face-auth-api-base"]');
  const metaOverride = normalizeApiBase(metaTag?.getAttribute("content"));
  if (metaOverride) return metaOverride;

  const params = new URLSearchParams(window.location.search);
  const queryOverride = normalizeApiBase(params.get("api_base"));
  if (queryOverride) return queryOverride;

  try {
    const storedOverride = normalizeApiBase(localStorage.getItem("face_auth_api_base"));
    if (storedOverride) return storedOverride;
  } catch {
    // Ignore storage access errors in restricted browsing contexts.
  }

  return DEFAULT_API_BASE;
}

const API_BASE = resolveApiBase();
const REQUIRED_STABLE_FRAMES = 8;
const COOLDOWN_MS = 1200;

const video = document.getElementById("video");
const canvas = document.getElementById("overlay");
const ctx = canvas.getContext("2d");
const startBtn = document.getElementById("startBtn");
const stopBtn = document.getElementById("stopBtn");
const modeSelect = document.getElementById("modeSelect");
const externalIdInput = document.getElementById("externalIdInput");
const stateBadge = document.getElementById("stateBadge");
const statusText = document.getElementById("statusText");
const fallbackBox = document.getElementById("fallbackBox");
const fallbackReason = document.getElementById("fallbackReason");

let stream = null;
let rafId = null;
let stableCount = 0;
let lastSentAt = 0;
let currentState = "SCANNING";
let currentCaption = "";
let detector = null;

function setUiState(state, message, caption = "") {
  currentState = state;
  currentCaption = caption;
  stateBadge.textContent = state;
  stateBadge.className = `badge state-${state}`;
  statusText.textContent = message;
}

async function initDetector() {
  if ("FaceDetector" in window) {
    detector = new window.FaceDetector({ fastMode: true, maxDetectedFaces: 5 });
  } else {
    detector = null;
  }
}

async function detectFaces(frameCanvas) {
  if (detector) {
    const raw = await detector.detect(frameCanvas);
    return raw.map((item) => ({
      x: item.boundingBox.x / frameCanvas.width,
      y: item.boundingBox.y / frameCanvas.height,
      w: item.boundingBox.width / frameCanvas.width,
      h: item.boundingBox.height / frameCanvas.height
    }));
  }
  return [{ x: 0.29, y: 0.19, w: 0.42, h: 0.62 }];
}

function isStablePrimaryFace(face) {
  const area = face.w * face.h;
  const cx = face.x + face.w / 2;
  const cy = face.y + face.h / 2;
  return area >= 0.08 && cx > 0.3 && cx < 0.7 && cy > 0.25 && cy < 0.75;
}

async function captureJpegBlob(srcCanvas) {
  return new Promise((resolve) => {
    srcCanvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.85);
  });
}

async function sendFrameForAuth(frameCanvas, primaryFace) {
  const now = Date.now();
  if (now - lastSentAt < COOLDOWN_MS) return;
  lastSentAt = now;

  const blob = await captureJpegBlob(frameCanvas);
  if (!blob) return;

  const form = new FormData();
  form.append("mode", modeSelect.value);
  form.append("device_id", navigator.userAgent.slice(0, 64));
  form.append("face_box", JSON.stringify(primaryFace));
  if (externalIdInput.value.trim()) {
    form.append("external_user_id", externalIdInput.value.trim());
  }
  form.append("frame", blob, "ephemeral.jpg");

  setUiState("SCANNING", "照合中...");

  try {
    const res = await fetch(`${API_BASE}/v1/face/${modeSelect.value}`, {
      method: "POST",
      body: form,
      credentials: "include"
    });
    let data = {};
    try {
      data = await res.json();
    } catch {
      data = {};
    }

    if (!res.ok) {
      setUiState("REJECTED", `拒否: ${data.reason_code || res.status}`, data.reason_code || "ERR");
      return;
    }

    const decision = data.decision || "REJECTED";
    const faceIdMasked = data.face_id ? `${data.face_id.slice(0, 8)}***` : "-";
    const scoreTxt = typeof data.score === "number" ? `score=${data.score.toFixed(3)}` : "";
    setUiState(decision, `判定: ${decision} (${data.reason_code || "OK"})`, `${faceIdMasked} ${scoreTxt}`.trim());

    if (decision === "GRAY_ZONE_CHALLENGE") {
      fallbackBox.classList.remove("hidden");
      fallbackReason.textContent = "類似度が曖昧帯です。再撮影するか2FAコードを入力してください。";
    } else {
      fallbackBox.classList.add("hidden");
    }
  } catch {
    setUiState("REJECTED", "通信エラー（Fail-Closed）", "NET_ERR");
  }
}

async function loop() {
  if (!stream) return;

  if (video.readyState >= 2) {
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;

    const workCanvas = document.createElement("canvas");
    workCanvas.width = canvas.width;
    workCanvas.height = canvas.height;
    const workCtx = workCanvas.getContext("2d");

    workCtx.save();
    workCtx.translate(workCanvas.width, 0);
    workCtx.scale(-1, 1);
    workCtx.drawImage(video, 0, 0, workCanvas.width, workCanvas.height);
    workCtx.restore();

    const faces = await detectFaces(workCanvas);
    renderFaceOverlay(ctx, canvas.width, canvas.height, faces, {
      mirror: false,
      state: currentState,
      primaryIndex: 0,
      caption: currentCaption
    });

    if (faces.length === 1 && isStablePrimaryFace(faces[0])) {
      stableCount += 1;
      if (stableCount >= REQUIRED_STABLE_FRAMES) {
        stableCount = 0;
        await sendFrameForAuth(workCanvas, faces[0]);
      }
    } else {
      stableCount = 0;
      if (faces.length > 1) {
        setUiState("REJECTED", "複数人の顔を検出しました（1名のみ映してください）", "MULTI_FACE");
      }
    }
  }

  rafId = requestAnimationFrame(loop);
}

startBtn.addEventListener("click", async () => {
  await initDetector();
  stream = await navigator.mediaDevices.getUserMedia({
    video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
    audio: false
  });
  video.srcObject = stream;
  await video.play();
  startBtn.disabled = true;
  stopBtn.disabled = false;
  setUiState("SCANNING", "顔をガイド枠内に合わせてください");
  rafId = requestAnimationFrame(loop);
});

stopBtn.addEventListener("click", () => {
  if (rafId) cancelAnimationFrame(rafId);
  if (stream) {
    stream.getTracks().forEach((t) => t.stop());
    stream = null;
  }
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  startBtn.disabled = false;
  stopBtn.disabled = true;
  setUiState("IDLE", "停止しました");
});
