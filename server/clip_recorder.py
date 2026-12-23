
import os
import cv2
import time
import threading
from collections import deque


class ClipRecorder:
    def __init__(
        self,
        save_dir="clips",
        pre_seconds=5,
        post_seconds=5,
        fps=5
    ):
        self.save_dir = save_dir
        self.pre_seconds = pre_seconds
        self.post_seconds = post_seconds
        self.fps = fps

        os.makedirs(self.save_dir, exist_ok=True)

        # 최근 프레임을 임시 보관
        self.frame_buffer = deque()

        # 이벤트별 녹화 상태
        self.recordings = {}

        self.lock = threading.Lock()

   
    
    def add_frame(self, frame, timestamp=None, person_boxes=None):
        """프레임을 임시 보관하고 이벤트 녹화 진행"""

        if timestamp is None:
            timestamp = time.time()

        if person_boxes is None:
            person_boxes = []

        completed = []

        with self.lock:
            self.frame_buffer.append(
                (timestamp, frame.copy(), list(person_boxes))
            )

            # 이벤트 발생 전 5초 프레임 유지
            cutoff = timestamp - self.pre_seconds

            while (
                self.frame_buffer
                and self.frame_buffer[0][0] < cutoff
            ):
                self.frame_buffer.popleft()

            # 진행 중인 이벤트에 프레임 추가
            for event_id, recording in list(self.recordings.items()):
                recording["frames"].append(
                    (timestamp, frame.copy(), list(person_boxes))
                )

                if timestamp >= recording["end_time"]:
                    completed.append(
                        (event_id, recording["frames"])
                    )
                    del self.recordings[event_id]

        # 영상 저장은 잠금 영역 밖에서 실행
        results = []

        for event_id, frames in completed:
            path = self._save_clip(event_id, frames)
            results.append((event_id, path))

        return results


    def start_event(self, event_id, timestamp=None):
        """이벤트 발생 시 이전 영상 5초 확보"""

        if timestamp is None:
            timestamp = time.time()

        with self.lock:
            before_frames = [
                item for item in self.frame_buffer
                if item[0] >= timestamp - self.pre_seconds
            ]

            self.recordings[event_id] = {
                "frames": list(before_frames),
                "end_time": timestamp + self.post_seconds
            }

    def _blur_people(self, frame, person_boxes):
        """사람 영역 블러 처리"""

        result = frame.copy()
        height, width = result.shape[:2]

        for box in person_boxes:
            x1, y1, x2, y2 = map(int, box)

            x1 = max(0, min(x1, width))
            x2 = max(0, min(x2, width))
            y1 = max(0, min(y1, height))
            y2 = max(0, min(y2, height))

            if x2 <= x1 or y2 <= y1:
                continue

            roi = result[y1:y2, x1:x2]

            if roi.size == 0:
                continue

            k = max(3, min(99, (min(roi.shape[:2]) // 3) | 1))
            result[y1:y2, x1:x2] = cv2.GaussianBlur(
                roi, (k, k), 0
            )

        return result

    
    def _save_clip(self, event_id, frames):
        """블러 처리 후 MP4 영상 저장"""

        if not frames:
            return None

        height, width = frames[0][1].shape[:2]

        filename = f"event_{event_id}.mp4"
        path = os.path.join(self.save_dir, filename)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(
            path, fourcc, self.fps, (width, height)
        )

        try:
            if not writer.isOpened():
                raise RuntimeError("영상 저장 장치를 열 수 없습니다.")

            for _, frame, person_boxes in frames:
                blurred = self._blur_people(frame, person_boxes)
                writer.write(blurred)

        finally:
            writer.release()

        return path

    def finish_all(self):
        """진행 중인 모든 이벤트 영상 저장"""

        completed = []

        with self.lock:
            for event_id, recording in list(self.recordings.items()):
                completed.append(
                    (event_id, recording["frames"])
                )

            self.recordings.clear()

        results = []

        for event_id, frames in completed:
            path = self._save_clip(event_id, frames)
            results.append((event_id, path))

        return results
