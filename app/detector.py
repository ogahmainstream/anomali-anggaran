import ast
from pathlib import Path
from typing import Any, Optional

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont

from app.config import DEFAULT_CONFIDENCE, MODEL_PATH

CLASS_COLORS = {
    "jalan_berlubang": (220, 30, 30),
    "jalan_retak": (245, 160, 0),
    "alat_excavator": (20, 100, 220),
    "alat_roller": (40, 160, 30),
}
FALLBACK_COLOR = (120, 120, 120)

DEFAULT_CLASSES: dict[int, str] = {
    0: "alat_excavator",
    1: "alat_roller",
    2: "jalan_berlubang",
    3: "jalan_retak",
}


class ONNXModel:
    def __init__(self, session: ort.InferenceSession, names: dict[int, str], model_path: Path) -> None:
        self.session = session
        self.names = names
        self.model_path = model_path


_model: Optional[ONNXModel] = None


def load_model(weights: Path) -> dict[str, Any]:
    global _model
    path = Path(weights)
    if path.suffix.lower() == ".pt":
        onnx_alt = path.with_suffix(".onnx")
        if onnx_alt.exists():
            path = onnx_alt
    elif not path.exists():
        onnx_alt = path.with_suffix(".onnx")
        if onnx_alt.exists():
            path = onnx_alt

    # Inisialisasi InferenceSession ONNX Runtime pada CPU
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])

    names = dict(DEFAULT_CLASSES)
    try:
        meta = session.get_modelmeta()
        if meta and meta.custom_metadata_map and "names" in meta.custom_metadata_map:
            parsed = ast.literal_eval(meta.custom_metadata_map["names"])
            if isinstance(parsed, dict):
                names = {int(k): str(v) for k, v in parsed.items()}
    except Exception:
        pass

    _model = ONNXModel(session=session, names=names, model_path=path)
    return {
        "loaded": True,
        "weights": str(path),
        "class_count": len(names),
        "classes": names,
    }


def get_model() -> Optional[ONNXModel]:
    global _model
    if _model is None and MODEL_PATH.exists():
        load_model(MODEL_PATH)
    return _model


def _letterbox(img: Image.Image, target_size: int = 640) -> tuple[np.ndarray, float, tuple[int, int]]:
    w, h = img.size
    scale = min(target_size / w, target_size / h)
    new_w = int(round(w * scale))
    new_h = int(round(h * scale))

    resized = img.resize((new_w, new_h), Image.Resampling.BILINEAR)
    canvas = Image.new("RGB", (target_size, target_size), (114, 114, 114))
    pad_x = (target_size - new_w) // 2
    pad_y = (target_size - new_h) // 2
    canvas.paste(resized, (pad_x, pad_y))

    blob = np.array(canvas, dtype=np.float32) / 255.0
    blob = np.transpose(blob, (2, 0, 1))
    blob = np.expand_dims(blob, axis=0)
    return blob, scale, (pad_x, pad_y)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float = 0.45) -> list[int]:
    if len(boxes) == 0:
        return []

    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]

    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        ovr = inter / (areas[i] + areas[order[1:]] - inter)

        inds = np.where(ovr <= iou_threshold)[0]
        order = order[inds + 1]

    return keep


def analyze_image(
    input_path: Path | str,
    output_annotated_path: Path | str,
    conf_threshold: float = DEFAULT_CONFIDENCE,
) -> dict[str, Any]:
    in_path = Path(input_path)
    out_path = Path(output_annotated_path)

    if not in_path.exists():
        raise FileNotFoundError(f"File gambar input tidak ditemukan: {in_path}")

    # Batasi nilai confidence threshold pada rentang aman 0.15 s.d. 0.70
    if conf_threshold < 0.15 or conf_threshold > 0.70:
        conf_threshold = DEFAULT_CONFIDENCE

    model = get_model()
    if model is None:
        raise RuntimeError("Model YOLOv8 ONNX belum termuat di memori.")

    with Image.open(in_path) as orig_img:
        orig_img = orig_img.convert("RGB")
        orig_w, orig_h = orig_img.size
        annotated_img = orig_img.copy()

    blob, scale, (pad_x, pad_y) = _letterbox(orig_img, target_size=640)

    input_name = model.session.get_inputs()[0].name
    outputs = model.session.run(None, {input_name: blob})
    # Output YOLOv8 shape: (1, 4 + num_classes, 8400)
    preds = np.transpose(outputs[0][0], (1, 0))

    boxes_cxcywh = preds[:, :4]
    class_scores = preds[:, 4:]

    class_ids = np.argmax(class_scores, axis=1)
    max_scores = np.max(class_scores, axis=1)

    conf_mask = max_scores >= conf_threshold
    filtered_boxes = boxes_cxcywh[conf_mask]
    filtered_scores = max_scores[conf_mask]
    filtered_classes = class_ids[conf_mask]

    detections: list[dict[str, Any]] = []
    class_names = model.names
    counts_by_class: dict[str, int] = {name: 0 for name in class_names.values()}

    if len(filtered_scores) > 0:
        cx = filtered_boxes[:, 0]
        cy = filtered_boxes[:, 1]
        bw = filtered_boxes[:, 2]
        bh = filtered_boxes[:, 3]

        x1 = np.clip((cx - bw / 2.0 - pad_x) / scale, 0, orig_w)
        y1 = np.clip((cy - bh / 2.0 - pad_y) / scale, 0, orig_h)
        x2 = np.clip((cx + bw / 2.0 - pad_x) / scale, 0, orig_w)
        y2 = np.clip((cy + bh / 2.0 - pad_y) / scale, 0, orig_h)

        boxes_xyxy = np.column_stack([x1, y1, x2, y2])

        # Batched multi-class NMS dengan offset kelas
        offset_boxes = boxes_xyxy + filtered_classes[:, None] * 4096.0
        keep_indices = _nms(offset_boxes, filtered_scores, iou_threshold=0.45)

        draw = ImageDraw.Draw(annotated_img)
        font = ImageFont.load_default()

        for idx in keep_indices:
            cls_id = int(filtered_classes[idx])
            cls_name = class_names.get(cls_id, f"kelas_{cls_id}")
            confidence = float(filtered_scores[idx])
            xyxy = [round(float(c), 1) for c in boxes_xyxy[idx]]

            counts_by_class[cls_name] = counts_by_class.get(cls_name, 0) + 1
            detections.append({
                "class_name": cls_name,
                "class_id": cls_id,
                "confidence": round(confidence, 4),
                "bbox": xyxy,
            })

            color = CLASS_COLORS.get(cls_name, FALLBACK_COLOR)
            bx1, by1, bx2, by2 = xyxy

            # Gambar bounding box tebal dan label kontras tinggi
            draw.rectangle([bx1, by1, bx2, by2], outline=color, width=3)

            label_text = f"{cls_name} {int(round(confidence * 100))}%"
            bbox_text = draw.textbbox((bx1, by1), label_text, font=font)
            tw = bbox_text[2] - bbox_text[0]
            th = bbox_text[3] - bbox_text[1]

            label_y1 = max(0, by1 - th - 6)
            label_y2 = by1
            label_x2 = bx1 + tw + 6

            draw.rectangle([bx1, label_y1, label_x2, label_y2], fill=color)
            draw.text((bx1 + 3, label_y1 + 1), label_text, fill=(255, 255, 255), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    annotated_img.save(out_path, format="JPEG", quality=85)

    total_detections = len(detections)
    if total_detections > 0:
        parts = [f"{cnt} {cname}" for cname, cnt in counts_by_class.items() if cnt > 0]
        visual_summary = f"Terdeteksi {' dan '.join(parts)} pada threshold {conf_threshold:.2f}"
    else:
        visual_summary = f"Tidak ada objek target terdeteksi pada threshold {conf_threshold:.2f}"

    return {
        "detections": detections,
        "counts_by_class": counts_by_class,
        "total_detections": total_detections,
        "visual_summary": visual_summary,
        "conf_threshold_used": conf_threshold,
    }
