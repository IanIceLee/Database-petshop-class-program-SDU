"""表单校验规则（注册页与后台客户录入共用，保证前后端同一套规则）。

规则来源：注册用户名只允许 26 个英文字母和 _ - .，不含数字与中文；
密码至少 6 位；电话选填，非空时为 6~20 位数字。
每个函数返回 None（通过）或一条中文提示，便于直接 flash。
"""
import re

USERNAME_RE = re.compile(r"^[A-Za-z_.\-]{2,20}$")
PHONE_RE = re.compile(r"^\d{6,20}$")

USERNAME_MIN, USERNAME_MAX = 2, 20
PASSWORD_MIN, PASSWORD_MAX = 6, 128
REAL_NAME_MAX = 64


def validate_username(username):
    if not username:
        return "请输入用户名"
    if not (USERNAME_MIN <= len(username) <= USERNAME_MAX):
        return f"用户名需 {USERNAME_MIN}~{USERNAME_MAX} 位"
    if not USERNAME_RE.match(username):
        return "用户名只能用英文字母和 _ - ."
    return None


def validate_password(password):
    if not password:
        return "请输入密码"
    if len(password) < PASSWORD_MIN:
        return f"密码至少 {PASSWORD_MIN} 位"
    if len(password) > PASSWORD_MAX:
        return f"密码最长 {PASSWORD_MAX} 位"
    return None


def validate_password2(password, password2):
    if password != password2:
        return "两次输入的密码不一致"
    return None


def validate_real_name(real_name):
    if real_name and len(real_name) > REAL_NAME_MAX:
        return f"姓名最长 {REAL_NAME_MAX} 字"
    return None


def validate_phone(phone):
    if phone and not PHONE_RE.match(phone):
        return "电话需为 6~20 位数字"
    return None
