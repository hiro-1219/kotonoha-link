from __future__ import annotations

import io
from datetime import datetime

from kotonoha_link.perception.models import PerceptionFrame


class UsbCameraSource:
    """Capture frames from a USB camera via OpenCV."""

    def __init__(
        self,
        *,
        device_index: int = 0,
        width: int = 640,
        height: int = 480,
        warmup_frames: int = 3,
    ) -> None:
        self.source_id = f"usb:{device_index}"
        self.device_index = device_index
        self.width = width
        self.height = height
        self.warmup_frames = warmup_frames

    def capture(self) -> PerceptionFrame:
        import cv2
        from PIL import Image

        cap = cv2.VideoCapture(self.device_index)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open camera device {self.device_index}")

        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            frame_bgr = None
            for _ in range(max(1, self.warmup_frames)):
                ok, frame_bgr = cap.read()
                if not ok or frame_bgr is None:
                    raise RuntimeError("Failed to read frame from camera")
            assert frame_bgr is not None
            height, width = frame_bgr.shape[:2]
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(rgb)
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85)
            return PerceptionFrame.create(
                source_id=self.source_id,
                image_jpeg=buffer.getvalue(),
                width=width,
                height=height,
                captured_at=datetime.now(),
            )
        finally:
            cap.release()

    @staticmethod
    def is_available(device_index: int = 0) -> bool:
        try:
            import cv2

            cap = cv2.VideoCapture(device_index)
            ok = cap.isOpened()
            cap.release()
            return ok
        except Exception:
            return False
