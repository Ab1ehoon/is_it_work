"""Webcam test: compare YOLO26 n / s. Press q in the window to go to the next model."""
import time
import cv2
from ultralytics import YOLO

for name in ["yolo26n.pt", "yolo26s.pt"]:
    model = YOLO(name)
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    times = []
    while True:
        ok, frame = cap.read()
        if not ok:
            print("cannot open webcam")
            break
        t = time.perf_counter()
        result = model(frame, verbose=False)[0]
        times.append((time.perf_counter() - t) * 1000)
        frame = result.plot()
        cv2.putText(frame, f"{name}  {times[-1]:.0f} ms",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        cv2.imshow("SafeWard test", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()
    if times:
        avg = sum(times[5:]) / max(len(times) - 5, 1)
        print(f"{name}: avg {avg:.0f} ms/frame ({len(times)} frames)")
