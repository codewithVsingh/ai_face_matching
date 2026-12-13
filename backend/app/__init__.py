import os

# OpenCV 5 prints a harmless "Targets are not supported by the new graph engine" warning on every
# model load. Must be set before cv2 is imported anywhere, so it lives at the package root.
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
