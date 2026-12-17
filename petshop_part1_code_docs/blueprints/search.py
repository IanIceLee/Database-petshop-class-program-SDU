"""以图搜图路由。"""
import os
import uuid

from flask import Blueprint, flash, redirect, render_template, request, url_for
from PIL import Image

import config
import db
from errors import BizError
from security import current_user
from services import search_service
import embed

bp = Blueprint("search", __name__)


@bp.route("/search", methods=["GET", "POST"])
def index():
    u = current_user()
    role = u["role"] if u else None
    with db.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT breed_id,breed_name FROM breed ORDER BY breed_id")
            breeds = cur.fetchall()
            cur.execute("SELECT * FROM category ORDER BY category_id")
            cats = cur.fetchall()

    results = []
    query_img = None
    if request.method == "POST":
        f = request.files.get("image")
        if not f or not f.filename:
            raise BizError("E2004", "请先选择一张图片")
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in config.ALLOWED_IMAGE_EXT:
            raise BizError("E2001", "仅支持 JPG/PNG 图片")
        data = f.read()
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise BizError("E2002", "图片过大，请压缩后重试（上限 5MB）")
        try:
            from io import BytesIO
            img = Image.open(BytesIO(data))
            img.verify()
        except Exception:
            raise BizError("E2003", "图片文件已损坏")
        name = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(config.UPLOAD_DIR, name)
        with open(path, "wb") as out:
            out.write(data)
        from io import BytesIO
        with Image.open(BytesIO(data)) as im:
            vec = embed.encode_image(im)
        results = search_service.search(
            vec, role=role,
            status=request.form.get("status"),
            breed_id=request.form.get("breed_id"),
            category_id=request.form.get("category_id"),
            min_price=request.form.get("min_price") or None,
            max_price=request.form.get("max_price") or None,
        )
        query_img = "uploads/" + name

    return render_template("search/index.html", results=results, query_img=query_img,
                           breeds=breeds, cats=cats, role=role,
                           status=request.form.get("status", "全部"))
