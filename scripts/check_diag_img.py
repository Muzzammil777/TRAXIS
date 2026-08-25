import cv2
import numpy as np

img = cv2.imread("data/diag_input.jpg")
if img is not None:
    print(f"Shape: {img.shape}")
    print(f"Mean RGB: {img.mean(axis=(0,1))}")
    print(f"Min RGB: {img.min()}, Max RGB: {img.max()}")
