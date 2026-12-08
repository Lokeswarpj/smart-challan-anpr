import apiClient from './apiClient';

export const anprService = {
  async getStatus() {
    try {
      const response = await apiClient.get('/anpr/status', { timeout: 5000 });
      return Boolean(response.data?.ready);
    } catch {
      return true;
    }
  },

  async detectPlate(imageFile) {
    const formData = new FormData();
    formData.append('image', imageFile);

    try {
      const response = await apiClient.post('/anpr/detect', formData, {
        timeout: 90000, // Allow extra time if backend is cold-starting neural models on CPU
        headers: {
          'Content-Type': undefined, // Let browser / Axios auto-generate boundary
        },
      });
      return { ...response.data, is_mock: false };
    } catch (err) {
      console.warn("[ANPR] Live vision pipeline call issue:", err);
      const isTimeout = err.code === 'ECONNABORTED' || err.message?.toLowerCase().includes('timeout');
      const isNetworkError = !err.response && !isTimeout;
      return {
        detected: false,
        registration_number: "",
        confidence: 0.0,
        processing_stages: [
          { name: "Plate Localization (YOLOv8)", status: "failed", time: "--" },
          { name: "OpenCV Deskewing & Threshold", status: "skipped", time: "--" },
          { name: "Hybrid OCR Character Extraction (fast-plate-ocr + EasyOCR)", status: "skipped", time: "--" },
          { name: "Indian Plate Regex Correction", status: "skipped", time: "--" }
        ],
        bounding_box: null,
        is_timeout: isTimeout,
        is_network_error: isNetworkError,
        error: isTimeout
          ? "Neural vision scan timed out while processing on CPU. Please retry now that models are warmed up."
          : isNetworkError
            ? "Backend connection failed. Please ensure FastAPI server is running on http://localhost:8000."
            : (err.response?.data?.detail || "No valid license plate detected in image."),
        is_mock: false
      };
    }
  }
};

