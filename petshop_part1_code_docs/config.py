"""系统配置：SeekDB 嵌入式实例由 pylibseekdb 拉起，PyMySQL 经 Unix socket 执行原生 SQL。"""
import os

ROOT = os.path.dirname(os.path.abspath(__file__))

# SeekDB 嵌入式实例数据目录（首次运行自动创建）
SEEKDB_DIR = os.path.join(ROOT, "data", "seekdb")
os.makedirs(SEEKDB_DIR, exist_ok=True)

# 业务数据库名
DATABASE = "petshop"

# 静态资源
PET_IMAGE_DIR = os.path.join(ROOT, "static", "pets")
UPLOAD_DIR = os.path.join(ROOT, "static", "uploads")
PLACEHOLDER = "img/placeholder.png"
for d in (PET_IMAGE_DIR, UPLOAD_DIR):
    os.makedirs(d, exist_ok=True)

# 上传限制
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png"}

# 检索参数
TOP_K = 10
PAGE_SIZE = 12

# Flask
SECRET_KEY = os.environ.get("PETSHOP_SECRET", "dev-secret-change-me-in-production")
HOST = "127.0.0.1"
# macOS 的 AirPlay 接收器（ControlCe）常驻占用 5000，故改用 5001
PORT = 5001
