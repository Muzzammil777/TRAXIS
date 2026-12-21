"""Shared CPU embedding for the laptop worker and offline evaluation."""

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps


MODEL = "mobilenet-v3-small-imagenet-v1"
MEAN = np.array([.485, .456, .406], dtype=np.float32)
STD = np.array([.229, .224, .225], dtype=np.float32)


def model_input(photo):
    image = ImageOps.pad(photo.convert("RGB"), (224, 224), method=Image.Resampling.BILINEAR,
                         color=(124, 116, 104))
    values = (np.asarray(image, dtype=np.float32) / 255 - MEAN) / STD
    return np.ascontiguousarray(values.transpose(2, 0, 1)[None, ...])


class AppearanceModel:
    def __init__(self, path):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
        if self.model.get_modelmeta().custom_metadata_map.get("traxis_model_version") != MODEL:
            raise ValueError("Use the TRAXIS MobileNet model exported by export_appearance_model.py.")

    def embed(self, photo):
        vector = self.model.run(None, {"vehicle": model_input(photo)})[0].reshape(-1)
        norm = np.linalg.norm(vector)
        if vector.shape != (576,) or not np.isfinite(norm) or norm <= 1e-6:
            raise ValueError("The model did not return a usable embedding.")
        return (vector / norm).tolist()
