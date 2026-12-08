"""
Master ANPR Pipeline Orchestrator
Part of: Vehicle Document Verification System using ANPR (Phase 2)
Integrates YOLOv8 Plate Localization, OpenCV Preprocessing, EasyOCR Extraction, and Regex Error Correction.
"""

import time
import io
import base64
import os
import re
import threading
import cv2
import numpy as np
from PIL import Image, ImageOps
import easyocr
import torch
try:
    from fast_plate_ocr import LicensePlateRecognizer
except Exception:
    LicensePlateRecognizer = None
from typing import Dict, Any, Optional, List, Union, Tuple
from app.services.anpr_detector import PlateDetector
from app.services.cv_preprocessor import preprocess_plate, build_contrast_clahe_strip, deskew_plate
from app.services.regex_service import process_and_correct_plate, clean_ocr_text, is_valid_plate, INDIAN_STATE_CODES

_init_lock = threading.RLock()


def decode_upright_image(image_bytes: bytes) -> Optional[np.ndarray]:
    """Decode raw image bytes into a BGR array while honoring JPEG EXIF orientation."""
    if not image_bytes:
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as pil_img:
            exif = pil_img.getexif()
            if exif and exif.get(274, 1) != 1:
                pil_img = ImageOps.exif_transpose(pil_img)
                return cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)
    except Exception:
        pass
    nparr = np.frombuffer(image_bytes, np.uint8)
    return cv2.imdecode(nparr, cv2.IMREAD_COLOR)

class ANPRService:
    _instance = None

    def __new__(cls, *args, **kwargs):
        # Thread-safe singleton pattern to avoid re-initializing heavy neural networks on every request
        if cls._instance is None:
            with _init_lock:
                if cls._instance is None:
                    cls._instance = super(ANPRService, cls).__new__(cls)
                    cls._instance._initialized = False
                    cls._instance._warmed_up = False
        return cls._instance

    def __init__(self, yolo_weights: Optional[str] = None):
        if self._initialized:
            return
            
        print("[ANPRService] Initializing Neural Vision Pipeline...")
        self.use_gpu = torch.cuda.is_available()
        print(f"[ANPRService] Hardware Acceleration (CUDA): {self.use_gpu}")

        # Balance PyTorch CPU threads so ONNXRuntime and PyTorch do not oversubscribe cores
        cpu_threads = min(4, max(2, (os.cpu_count() or 4) // 2))
        torch.set_num_threads(cpu_threads)
        print(f"[ANPRService] PyTorch CPU Compute Threads: {cpu_threads}")

        # 1. YOLOv8 Plate Detector
        self.detector = PlateDetector(weights_path=yolo_weights)

        # 2. Dedicated ONNX License-Plate OCR (fast primary engine for real HSRP/BH plates)
        self.plate_ocr = None
        if LicensePlateRecognizer is not None:
            try:
                print("[ANPRService] Initializing fast-plate-ocr ONNX Recognizer...")
                self.plate_ocr = LicensePlateRecognizer('cct-s-v2-global-model')
            except Exception as plate_err:
                print(f"[ANPRService] fast-plate-ocr notice (falling back to EasyOCR): {plate_err}")
                self.plate_ocr = None

        # 3. EasyOCR Reader (English alphanumeric whitelist, local offline fallback/consensus)
        print("[ANPRService] Initializing EasyOCR Reader...")
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        model_dir = os.path.join(base_dir, ".EasyOCR", "model")
        user_dir = os.path.join(base_dir, ".EasyOCR", "user_network")
        os.makedirs(user_dir, exist_ok=True)
        
        if os.path.exists(model_dir):
            self.ocr_reader = easyocr.Reader(
                ['en'], 
                gpu=self.use_gpu, 
                model_storage_directory=model_dir, 
                user_network_directory=user_dir, 
                download_enabled=False
            )
        else:
            self.ocr_reader = easyocr.Reader(['en'], gpu=self.use_gpu)

        # Warm up neural models with tiny dummy inference so ONNX/PyTorch operators
        # compile in the background before the user's very first scan.
        try:
            dummy_det = np.zeros((160, 320, 3), dtype=np.uint8)
            self.detector.model.predict(dummy_det, conf=0.25, verbose=False)
            dummy_ocr = np.full((48, 160, 3), 240, dtype=np.uint8)
            if self.plate_ocr is not None:
                self.plate_ocr.run(dummy_ocr, return_confidence=True)
            self.ocr_reader.readtext(
                dummy_ocr,
                allowlist='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ',
                paragraph=False,
                detail=1
            )
        except Exception as warm_err:
            print(f"[ANPRService] Warm-up warning: {warm_err}")

        self._warmed_up = True
        self._initialized = True
        print("[ANPRService] ANPR Vision Pipeline Ready.")

    def _disambiguate_digit_positions(
        self,
        plate_strip: np.ndarray,
        raw_text: str,
        final_plate: str,
        known_plates: Optional[List[str]] = None
    ) -> str:
        """
        When whole-line OCR reads a letter lookalike (e.g. L/I/A -> 4 or 1) at a mandatory
        digit slot, re-evaluates only those isolated character crops with a digits-only CRNN
        allowlist so English word priors cannot corrupt digits (e.g. KA41 vs KA11).
        """
        if not final_plate or not (7 <= len(final_plate) <= 10):
            return final_plate
        if known_plates and final_plate in known_plates:
            return final_plate

        raw_clean = clean_ocr_text(raw_text)
        if len(raw_clean) != len(final_plate):
            return final_plate

        is_bh = len(final_plate) >= 8 and final_plate[2:4] == "BH"
        m_dist = re.match(r'^[A-Z]{2}([0-9]{1,2})', final_plate)
        m_trail = re.search(r'[0-9]+$', final_plate)
        dist_indices = [0, 1] if is_bh else (list(range(m_dist.start(1), m_dist.end(1))) if m_dist else [2, 3])
        trail_start = m_trail.start() if m_trail else len(final_plate) - 4
        digit_indices = dist_indices + list(range(trail_start, len(final_plate)))
        ambiguous_letters = {'L', 'I', 'T', 'J', 'A', 'H', 'G', 'B', 'S', 'Z', 'O', 'D', 'Q'}
        flagged = [i for i in digit_indices if raw_clean[i] in ambiguous_letters]
        if not flagged:
            return final_plate

        try:
            gray = cv2.cvtColor(plate_strip, cv2.COLOR_BGR2GRAY) if len(plate_strip.shape) == 3 else plate_strip
            sh, sw = gray.shape
            _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            num_labels, _, stats, _ = cv2.connectedComponentsWithStats(th)

            boxes = []
            for lbl in range(1, num_labels):
                x, y, bw, bh, area = stats[lbl]
                if bh >= sh * 0.34 and bh <= sh * 0.88 and bw >= 4 and area >= 30:
                    boxes.append((int(x), int(y), int(bw), int(bh)))

            boxes.sort(key=lambda b: b[0])
            # Trim tiny far-left IND logo artifacts if component count exceeds plate length
            if len(boxes) > len(final_plate):
                boxes = [b for b in boxes if b[0] > int(sw * 0.05)]
                if len(boxes) > len(final_plate):
                    boxes = boxes[-len(final_plate):]

            if len(boxes) != len(final_plate):
                return final_plate

            med_bw = float(np.median([b[2] for b in boxes]))
            chars = list(final_plate)
            for idx in flagged:
                x, y, bw, bh = boxes[idx]
                ch_im = gray[max(0, y - 3):min(sh, y + bh + 3), max(0, x - 3):min(sw, x + bw + 3)]
                if ch_im.size == 0:
                    continue
                bg_val = int(np.percentile(ch_im, 90))
                ch_pad = cv2.copyMakeBorder(ch_im, 8, 8, 10, 10, cv2.BORDER_CONSTANT, value=bg_val)
                rec = self.ocr_reader.recognize(ch_pad, allowlist='0123456789', detail=1)
                if not rec:
                    continue
                pred_digit, pred_conf = rec[0][1].strip(), float(rec[0][2])
                if len(pred_digit) == 1 and pred_digit.isdigit() and pred_digit != chars[idx]:
                    width_ratio = bw / max(1.0, med_bw)
                    if pred_digit == '4' and raw_clean[idx] in ('L', 'A', 'H') and width_ratio >= 0.72 and pred_conf >= 0.20:
                        chars[idx] = '4'
                    elif pred_conf >= 0.65 and (pred_digit != '1' or width_ratio < 0.75):
                        chars[idx] = pred_digit

            updated = "".join(chars)
            if updated != final_plate and is_valid_plate(updated):
                return updated
        except Exception as err:
            print(f"[ANPRService] Digit disambiguation skipped: {err}")

        return final_plate

    def _disambiguate_mw_positions(
        self,
        cand_crop: np.ndarray,
        final_plate: str,
        known_plates: Optional[List[str]] = None
    ) -> str:
        """
        Resolves M <-> W OCR confusions in series letters [4:-4] on any Indian plate using
        scale-invariant center stroke distribution (M has upper-half center V, W has lower-half
        center V) combined with 180-degree rotational CRNN symmetry.
        """
        if not final_plate or not (7 <= len(final_plate) <= 10):
            return final_plate
        if known_plates and final_plate in known_plates:
            return final_plate

        m_series = re.match(r'^[A-Z]{2}[0-9]{1,2}([A-Z]{1,2})[0-9]{1,4}$', final_plate)
        if not m_series:
            return final_plate
        series_indices = [i for i in range(m_series.start(1), m_series.end(1)) if final_plate[i] in ('M', 'W')]
        if not series_indices or cand_crop is None or cand_crop.size == 0:
            return final_plate

        try:
            ch, cw = cand_crop.shape[:2]
            if ch <= 0 or cw <= 0:
                return final_plate
            aspect = cw / float(ch)
            is_twoline = aspect <= 2.45
            if is_twoline and ch >= 40:
                g0 = cv2.cvtColor(cand_crop, cv2.COLOR_BGR2GRAY) if len(cand_crop.shape) == 3 else cand_crop
                p2_0, p98_0 = np.percentile(g0, (2, 98))
                st0 = np.clip((g0.astype(np.float32) - p2_0) * (255.0 / max(1.0, p98_0 - p2_0)), 0, 255).astype(np.uint8)
                _, inv0 = cv2.threshold(st0, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                ys_s, ys_e = int(ch * 0.35), int(ch * 0.65)
                split_y = ys_s + int(np.argmin(inv0.mean(axis=1)[ys_s:ys_e]))
                work_crop = cand_crop[max(0, split_y - 2):, :]
            else:
                work_crop = cand_crop

            desk = deskew_plate(work_crop)
            g = cv2.cvtColor(desk, cv2.COLOR_BGR2GRAY) if len(desk.shape) == 3 else desk
            sc = 64.0 / max(1, g.shape[0])
            g = cv2.resize(g, (max(80, int(g.shape[1] * sc)), 64), interpolation=cv2.INTER_CUBIC)
            p2, p98 = np.percentile(g, (2, 98))
            st = np.clip((g.astype(np.float32) - p2) * (255.0 / max(1.0, p98 - p2)), 0, 255).astype(np.uint8)
            sh, sw = st.shape

            # Only trim top 14% on 1-line plates where bumper emblem padding can sit above plate frame
            top_trim = 0.04 if is_twoline else 0.14
            sub = st[int(sh * top_trim):int(sh * 0.94), int(sw * 0.03):int(sw * 0.97)]
            if sub.size == 0:
                return final_plate
            wh, ww = sub.shape
            inv = cv2.adaptiveThreshold(sub, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 21, 7)
            num, _, stats, _ = cv2.connectedComponentsWithStats(inv)

            boxes = []
            for lbl in range(1, num):
                x, y, bw, bh, area = stats[lbl]
                if wh * 0.28 <= bh <= wh * 0.92 and 2 <= bw <= int(ww * 0.22) and area >= 15:
                    boxes.append((int(x), int(y), int(bw), int(bh)))
            boxes.sort(key=lambda b: b[0])

            if len(boxes) < 6:
                return final_plate

            med_h = float(np.median([b[3] for b in boxes]))
            med_yc = float(np.median([b[1] + b[3] / 2.0 for b in boxes]))
            boxes = [
                b for b in boxes
                if abs((b[1] + b[3] / 2.0) - med_yc) <= med_h * 0.45 and b[3] >= med_h * 0.60
            ]
            if len(boxes) < 6:
                return final_plate

            med_bw = float(np.median([b[2] for b in boxes]))
            chars = list(final_plate)
            for idx in series_indices:
                from_right = len(final_plate) - idx
                if from_right > len(boxes):
                    continue
                x, y, bw, bh = boxes[-from_right]
                if bw < 4 or bw < med_bw * 0.72:
                    continue
                patch = inv[y:y + bh, x:x + bw]
                ch_n = cv2.resize(patch, (24, 32), interpolation=cv2.INTER_AREA) > 100
                top_mid = float(ch_n[:10, 7:17].mean())
                bot_mid = float(ch_n[22:, 7:17].mean())
                ys = np.where(ch_n[:, 7:17])[0]
                mid_y = float(np.mean(ys) / 31.0) if len(ys) else 0.5
                geom_diff = bot_mid - top_mid

                # 180-degree rotational CRNN verification (M rotated 180 deg == W)
                p_raw = 255 - cv2.copyMakeBorder(patch, 8, 8, 10, 10, cv2.BORDER_CONSTANT, value=0)
                p_rot = cv2.rotate(p_raw, cv2.ROTATE_180)
                r180 = self.ocr_reader.recognize(p_rot, allowlist='MW', detail=1)
                c180 = r180[0][1].strip() if r180 else '?'
                flip_vote = 'W' if c180 == 'M' else ('M' if c180 == 'W' else '?')

                cur = chars[idx]
                if cur == 'M' and geom_diff >= 0.16 and mid_y >= 0.53 and (flip_vote == 'W' or geom_diff >= 0.25):
                    chars[idx] = 'W'
                elif cur == 'W' and -geom_diff >= 0.16 and mid_y <= 0.47 and (flip_vote == 'M' or -geom_diff >= 0.25):
                    chars[idx] = 'M'

            updated = "".join(chars)
            if updated != final_plate and is_valid_plate(updated):
                return updated
        except Exception as err:
            print(f"[ANPRService] M/W disambiguation skipped: {err}")

        return final_plate

    def _run_plate_ocr_variants(
        self,
        cand_crop: np.ndarray,
        known_plates: Optional[List[str]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Runs dedicated fast-plate-ocr ONNX inference on raw and tight-cropped views (~25-40ms).
        Returns the highest-scoring decoded plate dict or None if unavailable.
        """
        if self.plate_ocr is None or cand_crop is None or cand_crop.size == 0:
            return None

        views = [cand_crop]
        gray = cv2.cvtColor(cand_crop, cv2.COLOR_BGR2GRAY) if len(cand_crop.shape) == 3 else cand_crop
        ch, cw = cand_crop.shape[:2]
        aspect = cw / float(max(1, ch))
        my = np.where(gray.mean(axis=1) > 45)[0]
        mx = np.where(gray.mean(axis=0) > 45)[0]
        if len(my) >= 12 and len(mx) >= 30:
            tight = cand_crop[my[0]:my[-1] + 1, mx[0]:mx[-1] + 1]
            if tight.shape[0] >= ch * 0.55 and tight.shape[1] >= cw * 0.65:
                if tight.shape != cand_crop.shape:
                    views.append(tight)
        # Inner plate band strips top/bottom bumper badges (e.g. car model emblems) and thick plate frames
        if ch >= 36 and cw >= 90 and aspect >= 1.6:
            inner_band = cand_crop[int(ch * 0.20):int(ch * 0.90), int(cw * 0.08):int(cw * 0.92)]
            if inner_band.shape[0] >= 18 and inner_band.shape[1] >= 60:
                views.append(inner_band)

        best = None
        best_score = -999.0

        def _consider_candidate(raw_plate: str, mean_conf: float, min_conf: float):
            nonlocal best, best_score
            if len(raw_plate) < 7:
                return
            corrected, is_valid, mod = process_and_correct_plate(raw_plate, known_plates)
            is_db_match = bool(known_plates and corrected in known_plates)
            score = (
                (12.0 if is_valid else 0.0)
                + (2.0 if is_db_match else 0.0)
                + (0.25 if mod == 1.0 else 0.0)
                + (mean_conf * 3.0)
                + (min_conf * 1.5)
            )
            if score > best_score:
                best_score = score
                best = {
                    "raw": raw_plate,
                    "plate": corrected,
                    "is_valid": is_valid,
                    "mod": mod,
                    "mean_conf": mean_conf,
                    "min_conf": min_conf,
                    "is_db_match": is_db_match,
                }

        # Two-line / square Indian plates (e.g. 2-wheelers, SUVs): deskew angle then split along horizontal ink valley
        if ch >= 40 and 0.75 <= aspect <= 2.45:
            try:
                work_2l = deskew_plate(cand_crop)
                gray_2l = cv2.cvtColor(work_2l, cv2.COLOR_BGR2GRAY) if len(work_2l.shape) == 3 else work_2l
                h2, _ = gray_2l.shape[:2]
                p2, p98 = np.percentile(gray_2l, (2, 98))
                st = np.clip((gray_2l.astype(np.float32) - p2) * (255.0 / max(1.0, p98 - p2)), 0, 255).astype(np.uint8)
                _, inv = cv2.threshold(st, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                row_ink = inv.mean(axis=1)
                y_start, y_end = int(h2 * 0.35), int(h2 * 0.65)
                if y_end > y_start:
                    split_y = y_start + int(np.argmin(row_ink[y_start:y_end]))
                    top_line = work_2l[:min(h2, split_y + 2), :]
                    bot_line = work_2l[max(0, split_y - 2):, :]
                    if top_line.shape[0] >= 12 and bot_line.shape[0] >= 12:
                        top_rgb = cv2.cvtColor(top_line, cv2.COLOR_BGR2RGB) if len(top_line.shape) == 3 else cv2.cvtColor(top_line, cv2.COLOR_GRAY2RGB)
                        bot_rgb = cv2.cvtColor(bot_line, cv2.COLOR_BGR2RGB) if len(bot_line.shape) == 3 else cv2.cvtColor(bot_line, cv2.COLOR_GRAY2RGB)
                        tp = self.plate_ocr.run(top_rgb, return_confidence=True)
                        bp = self.plate_ocr.run(bot_rgb, return_confidence=True)
                        if tp and bp:
                            t_raw = (tp[0].plate or "").replace("_", "").replace(" ", "").upper()
                            b_raw = (bp[0].plate or "").replace("_", "").replace(" ", "").upper()
                            if len(t_raw) >= 3 and len(b_raw) >= 3:
                                tp_probs = np.asarray(tp[0].char_probs, dtype=np.float32) if tp[0].char_probs is not None else np.array([], dtype=np.float32)
                                bp_probs = np.asarray(bp[0].char_probs, dtype=np.float32) if bp[0].char_probs is not None else np.array([], dtype=np.float32)
                                all_probs = np.concatenate([tp_probs, bp_probs]) if (tp_probs.size > 0 and bp_probs.size > 0) else np.array([], dtype=np.float32)
                                mean_c = float(np.mean(all_probs)) if all_probs.size > 0 else 0.0
                                min_c = float(np.min(all_probs)) if all_probs.size > 0 else 0.0
                                _consider_candidate(t_raw + b_raw, mean_c, min_c)
            except Exception:
                pass

        for view in views:
            try:
                rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB) if len(view.shape) == 3 else cv2.cvtColor(view, cv2.COLOR_GRAY2RGB)
                preds = self.plate_ocr.run(rgb, return_confidence=True)
                if not preds:
                    continue
                pred = preds[0]
                raw_plate = (pred.plate or "").replace("_", "").replace(" ", "").upper()
                probs = np.asarray(pred.char_probs, dtype=np.float32) if pred.char_probs is not None else np.array([], dtype=np.float32)
                mean_conf = float(np.mean(probs)) if probs.size > 0 else 0.0
                min_conf = float(np.min(probs)) if probs.size > 0 else 0.0
                _consider_candidate(raw_plate, mean_conf, min_conf)
            except Exception:
                continue

        return best

    def run_ocr(self, preprocessed_images: List[np.ndarray], known_plates: Optional[List[str]] = None) -> Tuple[str, float]:
        """
        Executes EasyOCR with character whitelist, confidence-based noise pruning,
        two-line / split plate layout reconstruction, and multi-candidate scoring.
        """
        whitelist = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        best_text = ""
        best_score = -1.0
        best_conf = 0.0

        DISCARD_WORDS = {
            'IND', 'INDIA', 'GOVT', 'POLICE', 'SUZUKI', 'MARUTI', 'HONDA', 
            'HYUNDAI', 'HERO', 'TOYOTA', 'BAJAJ', 'YAMAHA', 'TVS', 'TATA', 
            'MAHINDRA', 'MOTORS', 'DEALER', 'SHOWROOM', 'SERVICE', 'AUTOMOBILES'
        }
        DOC_REJECT_WORDS = {
            'PRINCIPAL', 'RECEPTION', 'COLLEGE', 'INSTITUTE', 'UNIVERSITY',
            'SCHOOL', 'TECHNOLOGY', 'ENGINEERING', 'HOSPITAL', 'DEPARTMENT',
            'ADDRESS', 'CONTACT', 'PHONE', 'MOBILE', 'EMAIL', 'WEBSITE',
            'HTTP', 'HTTPS', 'WWW', 'BLOOD', 'VALID', 'STUDENT', 'FACULTY'
        }

        for img in preprocessed_images:
            try:
                results = self.ocr_reader.readtext(
                    img,
                    allowlist=whitelist,
                    paragraph=False,
                    detail=1
                )
                if not results:
                    continue

                # Reject non-plate documents (ID cards, banners, phone directories):
                # 1. Presence of document/contact keywords or 7+ digit phone numbers
                raw_tokens = [re.sub(r'[^A-Za-z0-9]', '', t).upper() for _, t, _ in results]
                if any(tok in DOC_REJECT_WORDS or any(w in tok for w in ('PRINCIPAL', 'RECEPTION', 'COLLEGE', 'INSTITUTE')) for tok in raw_tokens):
                    continue
                if any(tok.isdigit() and len(tok) >= 7 for tok in raw_tokens):
                    continue
                if sum(1 for tok in raw_tokens if tok.isdigit() and len(tok) >= 5) >= 2:
                    continue

                # 2. Multi-line document check: Indian plates have at most 2 horizontal lines.
                # 3+ distinct Y-bands indicates an ID card, poster, or printed text block.
                readable_boxes = [b for b, t, c in results if float(c) >= 0.08 and abs(b[2][1] - b[0][1]) >= 8]
                if len(readable_boxes) >= 3:
                    y_heights = [abs(b[2][1] - b[0][1]) for b in readable_boxes]
                    med_bh = float(np.median(y_heights)) if y_heights else 20.0
                    y_centers = sorted([float(b[0][1] + b[2][1]) / 2.0 for b in readable_boxes])
                    y_clusters = 1
                    last_y = y_centers[0]
                    for yc in y_centers[1:]:
                        if yc - last_y > max(12.0, med_bh * 0.65):
                            y_clusters += 1
                            last_y = yc
                    if y_clusters >= 3:
                        continue

                # Filter out obvious dealer words, phone numbers, or isolated punctuation
                valid_detections = []
                for bbox, text, conf in results:
                    clean_piece = re.sub(r'[^A-Za-z0-9]', '', text).upper()
                    if not clean_piece or clean_piece in DISCARD_WORDS:
                        continue
                    # Ignore pure phone numbers (6+ digits)
                    if clean_piece.isdigit() and len(clean_piece) > 5:
                        continue
                    valid_detections.append((bbox, clean_piece, float(conf)))

                if not valid_detections:
                    continue

                # Generate candidates using different strategies:
                # 1. High-confidence filtered chunks (conf >= 0.20)
                # 2. All chunks
                candidate_sets = []
                high_conf_dets = [d for d in valid_detections if d[2] >= 0.20]
                if high_conf_dets:
                    candidate_sets.append(high_conf_dets)
                candidate_sets.append(valid_detections)

                for det_set in candidate_sets:
                    # Adaptive Y-band sorting (accounts for varying plate heights)
                    box_heights = [abs(d[0][2][1] - d[0][0][1]) for d in det_set]
                    med_h = np.median(box_heights) if box_heights else 25.0
                    y_band = max(15.0, med_h * 0.7)

                    # Strategy 1: Standard Reading Order (Top-to-Bottom by Y-band, then Left-to-Right by X)
                    sorted_by_reading_order = sorted(
                        det_set, 
                        key=lambda r: (round(r[0][0][1] / y_band), r[0][0][0])
                    )
                    cand_str_1 = "".join([d[1] for d in sorted_by_reading_order])

                    # Strategy 2: Two-Line / Square Plate Column Order (Left column GJ27 / FF, Right column 7002)
                    sorted_by_columns = sorted(
                        det_set,
                        key=lambda r: (round(r[0][0][0] / max(40.0, med_h * 2.0)), r[0][0][1])
                    )
                    cand_str_2 = "".join([d[1] for d in sorted_by_columns])

                    candidates_to_test = [cand_str_1]
                    if cand_str_2 != cand_str_1:
                        candidates_to_test.append(cand_str_2)

                    # Strategy 3: Structural Syntactic Recombination for 2-line and split plates (Prefix + Series + Suffix)
                    prefix_c, prefix_conf = "", 0.0
                    series_c, series_conf = "", 0.0
                    suffix_c, suffix_conf = "", 0.0

                    for d in det_set:
                        raw_c = d[1].strip("[]_ -.")
                        conf_val = float(d[2])
                        clean = raw_c
                        for st in INDIAN_STATE_CODES:
                            st_idx = raw_c.find(st)
                            if st_idx != -1 and len(raw_c[st_idx:]) >= 3 and raw_c[st_idx+2:st_idx+3].isdigit():
                                clean = raw_c[st_idx:]
                                break

                        is_state = any(clean.startswith(st) for st in INDIAN_STATE_CODES)
                        is_bh = bool(re.search(r'^[0-9OIZ]{2}(?:BH|8H)', clean))
                        if is_state or is_bh:
                            if conf_val > prefix_conf:
                                prefix_c = clean
                                prefix_conf = conf_val
                        elif clean.isdigit() and 3 <= len(clean) <= 4:
                            if conf_val > suffix_conf:
                                suffix_c = clean
                                suffix_conf = conf_val
                        elif clean.isalpha() and len(clean) <= 3 and clean not in DISCARD_WORDS:
                            if conf_val > series_conf:
                                series_c = clean
                                series_conf = conf_val

                    if prefix_c and suffix_c:
                        cand_str_3 = f"{prefix_c}{series_c}{suffix_c}"
                        if cand_str_3 not in candidates_to_test:
                            candidates_to_test.insert(0, cand_str_3)

                    avg_conf = float(np.mean([d[2] for d in det_set])) if det_set else 0.0

                    for cand_text in candidates_to_test:
                        if len(cand_text) >= 7:
                            corrected, is_valid, mod = process_and_correct_plate(cand_text, known_plates)
                            is_db_match = bool(known_plates and corrected in known_plates)
                            if not is_valid:
                                continue
                            # Reject very low-confidence OCR garbage unless strongly verified
                            if avg_conf < 0.22 and not (is_db_match and mod >= 0.98):
                                continue

                            # Scoring priorities:
                            # Bonus when raw OCR already matches valid format with minimal or no edits
                            exact_clean_bonus = 0.6 if mod == 1.0 else 0.0
                            length_bonus = 1.5 if (len(corrected) == 10 or (len(corrected) == 9 and len(corrected) > 3 and corrected[2].isdigit())) else 0.0
                            cmvr_bonus = 1.0 if (len(corrected) >= 6 and 'O' not in corrected[4:6]) else 0.0
                            
                            priority_score = (avg_conf * mod) + (3.0 if is_valid else 0.0) + length_bonus + cmvr_bonus + exact_clean_bonus

                            if priority_score > best_score:
                                best_score = priority_score
                                best_text = cand_text
                                best_conf = avg_conf

                            # EARLY EXIT: Exit immediately on DB-matched plate or high-confidence unmutated read.
                            # Mutated reads (mod < 1.0) continue so contrast-enhanced passes can compete fairly.
                            if is_valid and cmvr_bonus > 0 and len(corrected) >= 9 and (
                                (is_db_match and avg_conf >= 0.45) or
                                (mod == 1.0 and avg_conf >= 0.68)
                            ):
                                return best_text, best_conf
            except Exception as e:
                print(f"[ANPRService] OCR pass warning: {e}")

        return best_text, best_conf

    def process_image(
        self, 
        image_input: Union[str, bytes, np.ndarray], 
        known_plates: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        End-to-End Execution:
        Image -> YOLOv8 Multi-Candidate Plate Localization -> OpenCV Deskew/Enhance -> EasyOCR -> Positional Regex -> Telemetry
        """
        start_total = time.perf_counter()
        telemetry_stages = []

        # 1. Load and decode image (honoring smartphone JPEG EXIF orientation)
        if isinstance(image_input, str):
            try:
                with open(image_input, "rb") as f:
                    image = decode_upright_image(f.read())
            except Exception:
                image = cv2.imread(image_input)
        elif isinstance(image_input, bytes):
            image = decode_upright_image(image_input)
        elif isinstance(image_input, np.ndarray):
            image = image_input
        else:
            raise ValueError("Unsupported image input format.")

        if image is None or image.size == 0:
            raise ValueError("Could not decode valid image pixels.")

        # Cap oversized camera photos to max 1280px side for fast detection without losing plate detail
        raw_h, raw_w = image.shape[:2]
        max_dim = max(raw_h, raw_w)
        if max_dim > 1280:
            downscale = 1280.0 / max_dim
            image = cv2.resize(image, (int(raw_w * downscale), int(raw_h * downscale)), interpolation=cv2.INTER_AREA)

        orig_h, orig_w = image.shape[:2]

        # --- STAGE 1: Plate Detection (YOLOv8 Multi-Candidate) ---
        t1 = time.perf_counter()
        candidates = self.detector.detect_plate_candidates(image)
        if not candidates:
            single_crop, single_bbox, single_conf = self.detector.detect_plate(image)
            if single_crop is not None:
                candidates = [(single_crop, single_bbox, single_conf)]

        # Robust Fallback: If image itself is already a cropped license plate or tight viewport,
        # add full image as a fallback candidate so OCR always has direct visibility
        img_aspect = orig_w / float(orig_h) if orig_h > 0 else 1.0
        if not candidates:
            candidates = [(image, (0, 0, orig_w, orig_h), 0.70)]
        elif img_aspect >= 1.6 and len(candidates) < 2:
            candidates.append((image, (0, 0, orig_w, orig_h), 0.65))

        t_det = (time.perf_counter() - t1) * 1000
        telemetry_stages.append({
            "name": "Plate Localization (YOLOv8)",
            "status": "completed" if candidates else "failed",
            "time_ms": round(t_det, 1)
        })

        if not candidates:
            return {
                "detected": False,
                "registration_number": "",
                "raw_ocr": "",
                "confidence": 0.0,
                "is_valid_format": False,
                "bounding_box": None,
                "execution_time_ms": round(t_det, 1),
                "plate_image_base64": None,
                "pipeline_stages": telemetry_stages,
                "message": "No vehicle license plate detected in image."
            }

        # --- STAGES 2, 3, 4: Multi-Candidate Competitive OCR & Verification ---
        best_cand_result = None
        best_cand_score = -999.0
        
        t_prep_total = 0.0
        t_ocr_total = 0.0
        t_regex_total = 0.0

        for cand_crop, cand_bbox, cand_conf in candidates[:2]:
            if cand_crop is None or cand_crop.size == 0:
                continue

            # Standardize cropped plate height to 140px for optimal OCR character differentiation
            ch, cw = cand_crop.shape[:2]
            if ch > 0:
                scale = 140.0 / ch
                new_w = max(140, int(cw * scale))
                cand_crop_resized = cv2.resize(
                    cand_crop, (new_w, 140), 
                    interpolation=cv2.INTER_LANCZOS4 if scale > 1 else cv2.INTER_AREA
                )
            else:
                cand_crop_resized = cand_crop

            # Fast primary pass: dedicated license-plate ONNX recognizer (~25-45ms)
            t_onnx = time.perf_counter()
            onnx_res = self._run_plate_ocr_variants(cand_crop, known_plates)
            onnx_ms = (time.perf_counter() - t_onnx) * 1000

            onnx_fast_accept = bool(
                onnx_res
                and onnx_res["is_valid"]
                and (
                    (onnx_res["is_db_match"] and onnx_res["mean_conf"] >= 0.85 and onnx_res["min_conf"] >= 0.65)
                    or (onnx_res["mod"] == 1.0 and onnx_res["mean_conf"] >= 0.92 and onnx_res["min_conf"] >= 0.78)
                    or (onnx_res["mod"] >= 0.95 and onnx_res["mean_conf"] >= 0.91 and onnx_res["min_conf"] >= 0.62)
                )
            )

            if onnx_fast_accept:
                t_prep_total += 0.5
                t_ocr_total += onnx_ms
                raw_ocr_text = onnx_res["raw"]
                ocr_conf = onnx_res["mean_conf"]
                final_plate = onnx_res["plate"]
                is_valid = True
                conf_mod = onnx_res["mod"]
            else:
                t2 = time.perf_counter()
                # Clean bright margin prevents edge digits/letters from touching crop boundary
                padded_crop = cv2.copyMakeBorder(cand_crop_resized, 10, 10, 14, 14, cv2.BORDER_CONSTANT, value=(235, 235, 235))
                clahe_h = 120 if (ch > 0 and cw / float(ch) <= 2.45) else 64
                clahe_strip = build_contrast_clahe_strip(cand_crop, target_height=clahe_h)
                h, w = cand_crop_resized.shape[:2]
                # 3 focused passes: CLAHE strip, raw padded, HSRP-trimmed (or binarized) for fast CPU fallback
                ocr_images = [clahe_strip, padded_crop]
                if w > 80:
                    hsrp_trimmed = cand_crop_resized[:, int(w * 0.10):]
                    hsrp_trimmed_pad = cv2.copyMakeBorder(hsrp_trimmed, 10, 10, 14, 14, cv2.BORDER_CONSTANT, value=(235, 235, 235))
                    enhanced_trimmed, _ = preprocess_plate(hsrp_trimmed_pad)
                    ocr_images.append(enhanced_trimmed)
                else:
                    _, binarized = preprocess_plate(padded_crop)
                    ocr_images.append(binarized)
                t_prep_total += (time.perf_counter() - t2) * 1000

                t3 = time.perf_counter()
                # Skip O(N) fuzzy scan inside EasyOCR multi-pass loop; apply full DB matching once below
                raw_ocr_text, ocr_conf = self.run_ocr(ocr_images, known_plates=None)
                t_ocr_total += onnx_ms + (time.perf_counter() - t3) * 1000

                t4 = time.perf_counter()
                final_plate, is_valid, conf_mod = process_and_correct_plate(raw_ocr_text, known_plates)
                if is_valid and final_plate:
                    final_plate = self._disambiguate_digit_positions(clahe_strip, raw_ocr_text, final_plate, known_plates)

                # Hybrid fallback: prefer valid high-confidence ONNX over weaker EasyOCR misreads (e.g. W -> L/H)
                if onnx_res and onnx_res["is_valid"] and onnx_res["mean_conf"] >= 0.80:
                    if (
                        (not is_valid)
                        or (ocr_conf < 0.65 and onnx_res["mean_conf"] >= 0.84 and onnx_res["mod"] == 1.0)
                        or (onnx_res["mean_conf"] >= 0.88 and onnx_res["mean_conf"] > ocr_conf + 0.08)
                    ):
                        raw_ocr_text = onnx_res["raw"]
                        ocr_conf = onnx_res["mean_conf"]
                        final_plate = onnx_res["plate"]
                        is_valid = True
                        conf_mod = onnx_res["mod"]
                t_regex_total += (time.perf_counter() - t4) * 1000

            if is_valid and final_plate:
                final_plate = self._disambiguate_mw_positions(cand_crop, final_plate, known_plates)

            # Candidate Scoring:
            gray_cand = cv2.cvtColor(cand_crop, cv2.COLOR_BGR2GRAY) if len(cand_crop.shape) == 3 else cand_crop
            mean_lum = float(np.mean(gray_cand))
            lum_penalty = -3.0 if (mean_lum < 60.0 and not is_valid) else 0.0

            cand_score = (
                (12.0 if is_valid else 0.0) +
                (2.0 if len(final_plate) == 10 else (1.0 if len(final_plate) >= 8 else 0.0)) +
                (ocr_conf * 3.0) +
                (cand_conf * 1.5) +
                lum_penalty
            )

            if cand_score > best_cand_score:
                best_cand_score = cand_score
                best_cand_result = {
                    "crop": cand_crop_resized,
                    "bbox": cand_bbox,
                    "det_conf": cand_conf,
                    "raw_ocr": raw_ocr_text,
                    "ocr_conf": ocr_conf,
                    "final_plate": final_plate,
                    "is_valid": is_valid,
                    "conf_mod": conf_mod
                }

            # Early break if top candidate yields any valid registration plate
            if is_valid and len(final_plate) >= 8 and ocr_conf >= 0.30:
                break

        telemetry_stages.append({
            "name": "OpenCV Deskewing & Threshold",
            "status": "completed",
            "time_ms": round(t_prep_total, 1)
        })
        telemetry_stages.append({
            "name": "EasyOCR Character Extraction",
            "status": "completed",
            "time_ms": round(t_ocr_total, 1)
        })
        telemetry_stages.append({
            "name": "Indian Plate Regex Correction",
            "status": "completed",
            "time_ms": round(t_regex_total, 1)
        })

        total_time_ms = round((time.perf_counter() - start_total) * 1000, 1)

        if not best_cand_result:
            return {
                "detected": False,
                "registration_number": "",
                "raw_ocr": "",
                "confidence": 0.0,
                "is_valid_format": False,
                "bounding_box": None,
                "execution_time_ms": total_time_ms,
                "plate_image_base64": None,
                "pipeline_stages": telemetry_stages,
                "message": "No vehicle license plate detected in image."
            }

        winning_crop = best_cand_result["crop"]
        winning_bbox = best_cand_result["bbox"]
        det_conf = best_cand_result["det_conf"]
        raw_ocr_text = best_cand_result["raw_ocr"]
        ocr_conf = best_cand_result["ocr_conf"]
        final_plate = best_cand_result["final_plate"]
        is_valid = best_cand_result["is_valid"]
        conf_mod = best_cand_result["conf_mod"]

        # Base64 encode the winning cropped plate for officer visual confirmation
        _, buffer = cv2.imencode('.jpg', winning_crop)
        plate_b64 = f"data:image/jpeg;base64,{base64.b64encode(buffer).decode('utf-8')}"

        combined_confidence = round(float((det_conf * 0.4 + ocr_conf * 0.4 + conf_mod * 0.2)), 3)

        # Convert bounding box elements to native python ints for clean JSON serialization
        clean_bbox = [int(coord) for coord in winning_bbox] if winning_bbox else None

        if not is_valid or not final_plate:
            return {
                "detected": False,
                "registration_number": "",
                "raw_ocr": raw_ocr_text,
                "confidence": 0.0,
                "is_valid_format": False,
                "bounding_box": clean_bbox,
                "image_width": orig_w,
                "image_height": orig_h,
                "execution_time_ms": total_time_ms,
                "plate_image_base64": plate_b64,
                "pipeline_stages": telemetry_stages,
                "message": "Recognized text does not conform to valid Indian vehicle registration format."
            }

        return {
            "detected": True,
            "registration_number": final_plate,
            "raw_ocr": raw_ocr_text,
            "confidence": min(0.99, max(0.60, combined_confidence)),
            "is_valid_format": True,
            "bounding_box": clean_bbox,
            "image_width": orig_w,
            "image_height": orig_h,
            "execution_time_ms": total_time_ms,
            "plate_image_base64": plate_b64,
            "pipeline_stages": telemetry_stages
        }

# Global singleton helper
_global_anpr_instance = None

def get_anpr_service() -> ANPRService:
    global _global_anpr_instance
    if _global_anpr_instance is None:
        with _init_lock:
            if _global_anpr_instance is None:
                _global_anpr_instance = ANPRService()
    return _global_anpr_instance

def is_anpr_ready() -> bool:
    return bool(_global_anpr_instance is not None and getattr(_global_anpr_instance, "_warmed_up", False))

class LazyANPRServiceProxy:
    def __getattr__(self, name):
        return getattr(get_anpr_service(), name)

anpr_service = LazyANPRServiceProxy()
