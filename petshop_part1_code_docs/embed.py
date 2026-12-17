"""CLIP 图像编码器（单例加载模型，避免每次请求重复加载）。

模型：openai/clip-vit-base-patch32 → 512 维；输出统一做 L2 归一化后入库/查询。
预处理与入库保持一致：PIL 打开 → RGB → 按短边缩放到 256 → 中心裁 224 → CLIP processor。
"""
import os
import threading

import numpy as np
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

MODEL_NAME = "openai/clip-vit-base-patch32"

_lock = threading.Lock()
_model = None
_processor = None


def _load():
    global _model, _processor
    if _model is not None:
        return
    with _lock:
        if _model is not None:
            return
        _model = CLIPModel.from_pretrained(MODEL_NAME)
        _processor = CLIPProcessor.from_pretrained(MODEL_NAME)
        _model.eval()


def preprocess(img: Image.Image) -> Image.Image:
    """统一预处理：短边 256 → 中心裁 224，保证入库与查询同源。"""
    img = img.convert("RGB")
    w, h = img.size
    scale = 256.0 / min(w, h)
    new_w, new_h = round(w * scale), round(h * scale)
    img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - 224) // 2
    top = (new_h - 224) // 2
    return img.crop((left, top, left + 224, top + 224))


def encode_image(img: Image.Image, normalize: bool = True) -> np.ndarray:
    """返回 512 维 float32 向量；L2 归一化后入库/检索。"""
    _load()
    img = preprocess(img)
    inputs = _processor(images=img, return_tensors="pt")
    with torch.no_grad():
        vec = _model.get_image_features(**inputs)[0].numpy().astype(np.float32)
    if normalize:
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
    return vec


def encode_file(path: str) -> np.ndarray:
    with Image.open(path) as im:
        return encode_image(im)


def to_sql_literal(vec: np.ndarray) -> str:
    """转成 SeekDB VECTOR 列可接受的 SQL 字面量：'[0.1,0.2,...]'。"""
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"
