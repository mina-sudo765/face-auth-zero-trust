const STATE_STYLE = {
  SCANNING: { color: "#38bdf8", label: "SCANNING" },
  ENROLLED: { color: "#22c55e", label: "ENROLLED" },
  MATCH_ACCEPTED: { color: "#22c55e", label: "MATCH_ACCEPTED" },
  GRAY_ZONE_CHALLENGE: { color: "#eab308", label: "GRAY_ZONE_CHALLENGE" },
  DUPLICATE_CONFLICT: { color: "#ef4444", label: "DUPLICATE_CONFLICT" },
  REJECTED: { color: "#ef4444", label: "REJECTED" }
};

export function computeMirroredBox(face, width, height, mirror = true) {
  const boxW = face.w * width;
  const boxH = face.h * height;
  const rawX = face.x * width;
  const drawX = mirror ? width - (rawX + boxW) : rawX;
  const drawY = face.y * height;
  return { x: drawX, y: drawY, w: boxW, h: boxH };
}

export function renderFaceOverlay(ctx, width, height, faces, opts = {}) {
  const {
    mirror = true,
    state = "SCANNING",
    primaryIndex = 0,
    caption = ""
  } = opts;

  ctx.clearRect(0, 0, width, height);

  const guideW = width * 0.42;
  const guideH = height * 0.62;
  const guideX = (width - guideW) / 2;
  const guideY = (height - guideH) / 2;

  ctx.save();
  ctx.setLineDash([8, 6]);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.45)";
  ctx.lineWidth = 2;
  ctx.strokeRect(guideX, guideY, guideW, guideH);
  ctx.restore();

  if (!faces || faces.length === 0) {
    return;
  }

  const baseStyle = STATE_STYLE[state] || STATE_STYLE.SCANNING;

  faces.forEach((face, idx) => {
    const isPrimary = idx === primaryIndex;
    const isMultiConflict = faces.length > 1 && !isPrimary;
    const color = isMultiConflict ? "#f97316" : baseStyle.color;

    const { x: drawX, y: drawY, w: boxW, h: boxH } = computeMirroredBox(
      face,
      width,
      height,
      mirror
    );

    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = isPrimary ? 3 : 2;
    ctx.strokeRect(drawX, drawY, boxW, boxH);

    const tag = isPrimary
      ? `${baseStyle.label}${caption ? ` | ${caption}` : ""}`
      : `FACE #${idx + 1}`;

    ctx.font = "600 13px system-ui, sans-serif";
    const textW = ctx.measureText(tag).width + 12;
    const labelY = Math.max(22, drawY - 6);

    ctx.fillStyle = color;
    ctx.fillRect(drawX, labelY - 18, textW, 20);

    ctx.fillStyle = "#0b0f19";
    ctx.fillText(tag, drawX + 6, labelY - 4);
    ctx.restore();
  });
}
