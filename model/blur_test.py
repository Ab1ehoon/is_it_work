"""Find people with YOLO, blur them, save before/after images."""
import cv2
from ultralytics import YOLO

img = cv2.imread("person.jpg")
if img is None:
    raise SystemExit("person.jpg not found in C:\\dev\\is_it_work")
out = img.copy()
model = YOLO("yolo26n.pt")
boxes = model(img, classes=[0], verbose=False)[0].boxes.xyxy.int().tolist()
for x1, y1, x2, y2 in boxes:
    out[y1:y2, x1:x2] = cv2.GaussianBlur(out[y1:y2, x1:x2], (0, 0), sigmaX=25)
cv2.imwrite("blur_after.jpg", out)
cv2.imwrite("blur_compare.jpg", cv2.hconcat([img, out]))
print(f"people found: {len(boxes)} -> saved blur_after.jpg, blur_compare.jpg")
