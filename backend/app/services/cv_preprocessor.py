"""
OpenCV Image Preprocessor for Number Plate OCR
Part of: Vehicle Document Verification System using ANPR (Phase 2)
Implements deskewing, bilateral filtering, CLAHE contrast enhancement, and adaptive binarization.
"""

import cv2
import numpy as np
from typing import Tuple

def deskew_plate(image: np.ndarray) -> np.ndarray:
    """
    Detects angle of text/plate contours and rotates image horizontally.
    """
    try:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
        norm = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
        _, thresh = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        # Clear 2px edge frame so cropped ROI boundaries do not dominate contour angle
        if thresh.shape[0] > 6 and thresh.shape[1] > 6:
            thresh[:2, :] = 0
            thresh[-2:, :] = 0
            thresh[:, :2] = 0
            thresh[:, -2:] = 0

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        largest_area = 0
        best_angle = 0.0
        h, w = gray.shape
        total_area = h * w

        for c in contours:
            area = cv2.contourArea(c)
            if area > total_area * 0.2:
                rect = cv2.minAreaRect(c)
                rw, rh = rect[1]
                angle = rect[2]
                if rw < rh:
                    angle -= 90.0
                if angle > 45.0:
                    angle -= 90.0
                elif angle < -45.0:
                    angle += 90.0
                if abs(angle) < 35.0 and area > largest_area:
                    largest_area = area
                    best_angle = angle

        if 1.0 < abs(best_angle) < 35.0:
            center = (w / 2.0, h / 2.0)
            M = cv2.getRotationMatrix2D(center, best_angle, 1.0)
            deskewed = cv2.warpAffine(
                image, M, (w, h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE
            )
            return deskewed
    except Exception:
        pass
        
    return image

def unsharp_mask(image: np.ndarray, amount: float = 1.8) -> np.ndarray:
    """
    Sharpens edges to cleanly separate fine strokes like 7, 1, I, H
    and prevent them from merging into curved shapes like 0, 6, or D.
    """
    blurred = cv2.GaussianBlur(image, (5, 5), 1.0)
    sharpened = float(amount + 1.0) * image - float(amount) * blurred
    return np.clip(sharpened, 0, 255).astype(np.uint8)

def enhance_plate_contrast(gray: np.ndarray) -> np.ndarray:
    """
    Applies Contrast Limited Adaptive Histogram Equalization (CLAHE)
    to handle uneven lighting, glare, or deep shadows on license plates.
    """
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    return enhanced

def preprocess_plate(plate_bgr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Complete OpenCV preprocessing pipeline:
    1. Deskew perspective angle
    2. Resize to high-clarity OCR height (~140px) while maintaining aspect ratio
    3. Bilateral filter for edge-preserving denoising
    4. Unsharp masking to accentuate thin character strokes (e.g. 7, 1, H)
    5. CLAHE contrast enhancement
    6. Otsu's adaptive binarization
    Returns: (enhanced_grayscale, binarized_threshold)
    """
    if plate_bgr is None or plate_bgr.size == 0:
        raise ValueError("Invalid or empty image provided to preprocessor.")

    # 1. Deskew
    aligned = deskew_plate(plate_bgr)

    # 2. Convert to Grayscale
    if len(aligned.shape) == 3:
        gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    else:
        gray = aligned

    # 3. Standardize scale (height ~140px for optimal OCR stroke separation)
    h, w = gray.shape
    if h < 120 or h > 240:
        scale = 140.0 / h
        new_w = int(w * scale)
        gray = cv2.resize(gray, (new_w, 140), interpolation=cv2.INTER_LANCZOS4 if scale > 1 else cv2.INTER_AREA)

    # 4. Mild edge-preserving filtering (avoids blurring thin strokes like 4 and M)
    denoised = cv2.bilateralFilter(gray, 5, 35, 35)

    # 5. Gentle unsharp masking for stroke separation without halo artifacts
    sharpened = unsharp_mask(denoised, amount=0.75)

    # 6. CLAHE contrast adjustment
    enhanced = enhance_plate_contrast(sharpened)

    # 7. Adaptive Otsu Binarization
    _, binarized = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Ensure background is bright and characters are dark (or vice versa for OCR)
    # Check if border is mostly white; if inverted, invert back
    total_pixels = binarized.size
    white_pixels = cv2.countNonZero(binarized)
    if white_pixels < total_pixels * 0.4:  # White characters on dark background
        binarized = cv2.bitwise_not(binarized)

    return enhanced, binarized


def build_contrast_clahe_strip(plate_bgr: np.ndarray, target_height: int = 64) -> np.ndarray:
    """
    Produces a clean, non-blurred, percentile-stretched CLAHE plate strip at optimal
    EasyOCR height using replicate edge padding so shadowed bumper plates keep stroke detail.
    """
    aligned = deskew_plate(plate_bgr)
    gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY) if len(aligned.shape) == 3 else aligned

    # Trim dark bumper framing around plate body when plate interior is brighter
    row_means = gray.mean(axis=1)
    col_means = gray.mean(axis=0)
    bright_thresh_y = max(35.0, float(np.percentile(row_means, 25)))
    bright_thresh_x = max(35.0, float(np.percentile(col_means, 25)))
    y_idx = np.where(row_means >= bright_thresh_y)[0]
    x_idx = np.where(col_means >= bright_thresh_x)[0]
    if len(y_idx) >= 12 and len(x_idx) >= 30:
        # Keep only when trim still preserves majority of plate area
        trimmed = gray[y_idx[0]:y_idx[-1] + 1, x_idx[0]:x_idx[-1] + 1]
        if trimmed.shape[0] >= gray.shape[0] * 0.55 and trimmed.shape[1] >= gray.shape[1] * 0.65:
            gray = trimmed

    h, w = gray.shape
    scale = float(target_height) / max(1, h)
    new_w = max(80, int(w * scale))
    resized = cv2.resize(gray, (new_w, target_height), interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)

    p2, p98 = np.percentile(resized, (2, 98))
    stretched = np.clip((resized.astype(np.float32) - p2) * (255.0 / max(1.0, p98 - p2)), 0, 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 4)).apply(stretched)
    return cv2.copyMakeBorder(clahe, 8, 8, 12, 12, cv2.BORDER_REPLICATE)

