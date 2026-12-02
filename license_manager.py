# -*- coding: utf-8 -*-
"""商业授权核心（本地防君子方案）：主密令 / 恢复码 / 登录密令 /
机器码绑定 / HMAC 签名授权码 / 到期校验 / 客户台账 / 客户版配置导出。

安全边界（务必知悉）：这是本地 Python 工具，懂技术的客户可改源码或配置，
因此本方案只能防「误改、随手复制、忘记续费」，无法防蓄意破解。
真要强制授权需改造成服务端校验（客户端联网验签）——可作为后续升级。

配置统一存 config.json，字段：
  output_dir      保存位置
  role            owner（开发机）/ client（客户机）
  passcode        用户登录密令（混淆）
  admin.pwd       主密令（混淆）
  admin.recovery  恢复码（混淆）
  license         本机激活信息 {token,label,expire,activated_machines,...}
  clients         已签发授权台账（list）
  sign_salt       签名盐（混淆，内置默认，客户版配置不带）
"""
import base64
import csv
import ctypes
import hashlib
import hmac
import json
import platform
import sys
import time
import uuid
from pathlib import Path

_IS_WIN = sys.platform == "win32"
_IS_MAC = sys.platform == "darwin"
if _IS_WIN:
    import ctypes.wintypes as wt
else:
    wt = None  # 非 Windows 平台占位，DPAPI 相关代码不会被触碰

try:
    import app_paths
    HERE = app_paths.data_dir()
except Exception:
    HERE = Path(__file__).resolve().parent
# 注意：不要再用 Path(__file__).parent 覆盖 HERE——打包模式下那会指向
# 临时解压目录，config/activation 每次运行都丢失（曾导致 exe 反复初始化）。
CONFIG_FILE = HERE / "config.json"
# 独立激活凭证：与 config.json 分离，软件更新/配置重置后依然有效，
# 且不含明文激活码（激活码用完即弃，客户机不留码）。
ACTIVATION_FILE = HERE / "activation.json"

# 内置默认签名盐（混淆存储）。签发与验签都用它——本地方案防君子。
_DEFAULT_SALT_SEED = b"mushroom-studio::license::v1"
_SALT_KEY = hashlib.sha256(_DEFAULT_SALT_SEED).digest()
_XOR = 0x5A

# 授权码前缀
TOKEN_PREFIX = "MC"

# 激活码固定永久有效（一次性付费凭证，激活后终身使用）
PERMANENT_EXPIRE = "2099-12-31"


# ---------------- Windows DPAPI：凭证绑定「本机 + 当前用户」 ----------------
# 用系统级密钥加密，复制 activation.json 到别的电脑/别的 Windows 账户都解不开，
# 这是纯本地方案里最强的一道，且不需要联网、不需要额外依赖。
if _IS_WIN:
    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]

    _DPAPI_OK = False
    try:
        _crypt32 = ctypes.windll.crypt32
        _kernel32 = ctypes.windll.kernel32
        _crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), wt.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_DATA_BLOB)]
        _crypt32.CryptProtectData.restype = wt.BOOL
        _crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wt.LPWSTR),
            ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
            wt.DWORD, ctypes.POINTER(_DATA_BLOB)]
        _crypt32.CryptUnprotectData.restype = wt.BOOL
        _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        _kernel32.LocalFree.restype = ctypes.c_void_p
        _DPAPI_OK = True
    except Exception:
        _DPAPI_OK = False
else:
    _DPAPI_OK = False


def _dpapi_entropy() -> bytes:
    """附加熵：程序内置固定串，进一步阻止跨程序/手工解密。"""
    return hashlib.sha256(_DEFAULT_SALT_SEED + b"::dpapi::activation-v2").digest()


def dpapi_protect(data: bytes) -> tuple:
    """加密：返回 (是否成功, base64 密文或错误说明)。"""
    if not _DPAPI_OK:
        return False, "DPAPI 不可用"
    try:
        src = (ctypes.c_byte * len(data)).from_buffer_copy(data)
        blob_in = _DATA_BLOB(len(data), ctypes.cast(src, ctypes.POINTER(ctypes.c_byte)))
        ent = _dpapi_entropy()
        esrc = (ctypes.c_byte * len(ent)).from_buffer_copy(ent)
        blob_ent = _DATA_BLOB(len(ent), ctypes.cast(esrc, ctypes.POINTER(ctypes.c_byte)))
        blob_out = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN=0x1：禁止弹系统对话框，静默失败
        if not _crypt32.CryptProtectData(ctypes.byref(blob_in), None,
                                         ctypes.byref(blob_ent), None, None,
                                         0x1, ctypes.byref(blob_out)):
            return False, "系统加密失败"
        try:
            raw = ctypes.string_at(blob_out.pbData, blob_out.cbData)
            return True, base64.b64encode(raw).decode("ascii")
        finally:
            _kernel32.LocalFree(blob_out.pbData)
    except Exception as exc:
        return False, str(exc)


def dpapi_unprotect(stored: str) -> tuple:
    """解密：返回 (是否成功, 明文字节或错误说明)。跨机/跨用户会失败。"""
    if not _DPAPI_OK:
        return False, "DPAPI 不可用"
    try:
        raw = base64.b64decode(str(stored).encode("ascii"))
        src = (ctypes.c_byte * len(raw)).from_buffer_copy(raw)
        blob_in = _DATA_BLOB(len(raw), ctypes.cast(src, ctypes.POINTER(ctypes.c_byte)))
        ent = _dpapi_entropy()
        esrc = (ctypes.c_byte * len(ent)).from_buffer_copy(ent)
        blob_ent = _DATA_BLOB(len(ent), ctypes.cast(esrc, ctypes.POINTER(ctypes.c_byte)))
        blob_out = _DATA_BLOB()
        if not _crypt32.CryptUnprotectData(ctypes.byref(blob_in), None,
                                           ctypes.byref(blob_ent), None, None,
                                           0x1, ctypes.byref(blob_out)):
            return False, "凭证与本机/当前用户不匹配"
        try:
            return True, bytes(ctypes.string_at(blob_out.pbData, blob_out.cbData))
        finally:
            _kernel32.LocalFree(blob_out.pbData)
    except Exception as exc:
        return False, str(exc)


# ---------------- macOS / 其他平台：凭证安全存储 ----------------
# macOS 没有 DPAPI。这里用「内置熵流加密 + HMAC 签名 + 机器码绑定」组合：
#   - activation.json 内容流加密（防直接明文阅读/手改字段）
#   - 字段签名含机器码，check_access 校验 machine——复制到别的 Mac 直接被拒
# 防护强度低于 Windows DPAPI（不能绑定系统用户），与本方案「防君子」定位一致。
_MAC_ENTROPY = hashlib.sha256(_DEFAULT_SALT_SEED + b"::mac::activation-v2").digest()


def _mac_stream(data: bytes) -> bytes:
    """固定熵 SHA-256 链式 keystream 异或（对称，加解密同一函数）。"""
    keystream = b""
    seed = _MAC_ENTROPY
    while len(keystream) < len(data):
        seed = hashlib.sha256(seed).digest()
        keystream += seed
    return bytes(a ^ b for a, b in zip(data, keystream))


def _secure_protect(data: bytes) -> tuple:
    """平台统一加密入口：Windows→DPAPI，macOS→流加密。返回 (ok, 存储串)。"""
    if _DPAPI_OK:
        return dpapi_protect(data)
    if _IS_MAC:
        try:
            return True, base64.b64encode(_mac_stream(data)).decode("ascii")
        except Exception as exc:
            return False, str(exc)
    return False, "当前平台无可用凭证加密"


def _secure_unprotect(stored: str) -> tuple:
    """平台统一解密入口。返回 (ok, 明文字节或错误说明)。"""
    if _DPAPI_OK:
        return dpapi_unprotect(stored)
    if _IS_MAC:
        try:
            return True, _mac_stream(base64.b64decode(str(stored).encode("ascii")))
        except Exception:
            return False, "凭证内容损坏"
    return False, "当前平台无可用凭证解密"


# ---------------- 独立激活凭证（抗软件更新 + DPAPI 防转发） ----------------
def _activation_sig(label: str, machine: str, activated_at: str) -> str:
    """凭证签名：用内置固定种子（不依赖 config），config 被重置也能验。"""
    raw = "%s|%s|%s" % (label, machine, activated_at)
    return hmac.new(_DEFAULT_SALT_SEED, raw.encode("utf-8"),
                    hashlib.sha256).hexdigest()[:16].upper()


def load_activation() -> dict:
    """读取本机激活凭证：DPAPI 解密（跨机/跨用户失败）→ HMAC 验签。

    兼容旧版明文凭证（无 c 字段）：仅验签，供已激活用户平滑升级。
    """
    try:
        a = json.loads(ACTIVATION_FILE.read_text(encoding="utf-8"))
        if not isinstance(a, dict):
            return {}
        if a.get("c"):  # 新版加密凭证（Windows=DPAPI / macOS=流加密）
            ok, plain = _secure_unprotect(str(a["c"]))
            if not ok:
                return {}
            a = json.loads(plain.decode("utf-8"))
            if not isinstance(a, dict):
                return {}
        lab = str(a.get("l") or "")
        mc = str(a.get("m") or "")
        at = str(a.get("t") or "")
        sig = str(a.get("s") or "")
        if not lab or not sig:
            return {}
        if not hmac.compare_digest(_activation_sig(lab, mc, at), sig):
            return {}
        return {"label": lab, "machine": mc, "activated_at": at}
    except Exception:
        return {}


def save_activation(label: str, machine: str = "") -> bool:
    """写入激活凭证：Windows 用 DPAPI 加密，macOS 用流加密；失败回落明文。"""
    at = now_str()
    a = {"l": str(label), "m": str(machine), "t": at,
         "s": _activation_sig(str(label), str(machine), at)}
    ok, cipher = _secure_protect(json.dumps(a, ensure_ascii=False).encode("utf-8"))
    if ok:
        a = {"v": 2, "c": cipher}
    try:
        ACTIVATION_FILE.write_text(json.dumps(a, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        if _IS_MAC:
            try:  # macOS：收紧文件权限，仅当前用户可读写
                import os as _os
                _os.chmod(ACTIVATION_FILE, 0o600)
            except Exception:
                pass
        return True
    except Exception:
        return False


def clear_activation() -> bool:
    """清除本机激活凭证（仅供管理/重置用）。"""
    try:
        if ACTIVATION_FILE.exists():
            ACTIVATION_FILE.unlink()
        return True
    except Exception:
        return False


# ---------------- 混淆工具（与 GUI 端一致，独立实现避免循环 import） ----------------
def obfuscate(plain: str) -> str:
    if not plain:
        return ""
    try:
        raw = str(plain).encode("utf-8")
        return base64.b64encode(bytes(b ^ _XOR for b in raw)).decode("ascii")
    except Exception:
        return ""


def deobfuscate(stored: str) -> str:
    if not stored:
        return ""
    try:
        raw = base64.b64decode(str(stored).encode("ascii"))
        return bytes(b ^ _XOR for b in raw).decode("utf-8")
    except Exception:
        return ""


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


# ---------------- 配置读写 ----------------
def load() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(cfg: dict):
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        return True
    except Exception:
        return False


def _sign_salt(cfg: dict) -> bytes:
    """签名盐：配置里若有则用配置值，否则用内置默认。"""
    raw = deobfuscate(str(cfg.get("sign_salt") or ""))
    return (raw or _DEFAULT_SALT_SEED.decode()).encode("utf-8")


# ---------------- 强化硬件指纹（防转发核心） ----------------
# 指纹算法版本按平台固定，软件更新不得改动拼接顺序/盐，否则老客户会被
# 误判为换机。Windows=HWFP2（注册表多因子），macOS=HWFP2M（IOPlatformUUID）。
_FP_VERSION_WIN = "HWFP2"
_FP_VERSION_MAC = "HWFP2M"
_FP_CACHE = None


def _fp_version() -> str:
    return _FP_VERSION_MAC if _IS_MAC else _FP_VERSION_WIN


def _reg_value(root, path: str, name: str) -> str:
    """读注册表值；失败返回空串。纯 Python，无子进程、不依赖 wmic。"""
    try:
        import winreg
        with winreg.OpenKey(root, path) as key:
            val, _ = winreg.QueryValueEx(key, name)
            val = str(val or "").strip()
            return val if val and val.upper() not in ("NONE", "NULL") else ""
    except Exception:
        return ""


def _mac_hw_parts() -> list:
    """macOS 硬件标识：IOPlatformUUID（换机不同、重装不变）+ MAC 地址。

    IOPlatformUUID 是 Apple 固件级唯一标识，等价于 Windows MachineGuid。
    """
    parts = []
    try:
        import subprocess as _sp
        out = _sp.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                      capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if "IOPlatformUUID" in line and "=" in line:
                val = line.split("=", 1)[1].strip().strip('"')
                if val:
                    parts.append(val)
                break
    except Exception:
        pass
    try:
        parts.append(hex(uuid.getnode())[2:].upper())
    except Exception:
        pass
    return [p for p in parts if p]


def _hardware_parts() -> list:
    """采集多因子硬件标识（按平台分支，无外部进程依赖）：
      Windows：MachineGuid + CPU 处理器名 + 主板 UUID/序列号 + MAC 地址
      macOS：  IOPlatformUUID + MAC 地址
    任一读取失败自动降级，用读到的因子；全部失败才回退计算机名。
    """
    if _IS_MAC:
        return _mac_hw_parts()
    parts = []
    try:
        import winreg
        hklm = winreg.HKEY_LOCAL_MACHINE
    except Exception:
        hklm = None
    if hklm is not None:
        parts.append(_reg_value(hklm, r"SOFTWARE\Microsoft\Cryptography", "MachineGuid"))
        parts.append(_reg_value(hklm,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
                                "ProcessorNameString"))
        parts.append(_reg_value(hklm, r"HARDWARE\DESCRIPTION\System\BIOS", "SystemUUID"))
        parts.append(_reg_value(hklm, r"HARDWARE\DESCRIPTION\System\BIOS", "SystemSerialNumber"))
    try:
        parts.append(hex(uuid.getnode())[2:].upper())
    except Exception:
        pass
    return [p for p in parts if p]


def machine_code() -> str:
    """生成稳定硬件指纹 XXXX-XXXX-XXXX-XXXX（多因子哈希，按平台算法）。

    纯软件因子（计算机名/用户名）不再参与，防止改名/换账户绕过。
    因子读取失败自动降级到 MAC，保证老机器仍可启动。
    """
    global _FP_CACHE
    if _FP_CACHE:
        return _FP_CACHE
    parts = _hardware_parts()
    if not parts:
        parts = [platform.node(), platform.system()]  # 极端降级
    raw = "%s|%s" % (_fp_version(), "|".join(parts))
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()
    _FP_CACHE = "-".join(h[i:i + 4] for i in (0, 4, 8, 12))
    return _FP_CACHE


# ---------------- 日期 ----------------
def today_str() -> str:
    return time.strftime("%Y-%m-%d")


def now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _date_ok(expire: str) -> bool:
    """到期日 YYYY-MM-DD：今天 <= 到期日则有效。格式坏则视为无效。"""
    try:
        return time.strftime("%Y-%m-%d") <= str(expire)[:10]
    except Exception:
        return False


# ---------------- 恢复码 ----------------
def gen_recovery() -> str:
    """生成 16 位恢复码，形如 ABCD-EFGH-IJKL-MNOP。"""
    raw = uuid.uuid4().hex[:16].upper()
    return "-".join(raw[i:i + 4] for i in (0, 4, 8, 12))


# ---------------- 角色与初始化 ----------------
def is_owner(cfg: dict = None) -> bool:
    cfg = cfg if cfg is not None else load()
    return str(cfg.get("role") or "owner") == "owner"


def needs_owner_init(cfg: dict = None) -> bool:
    """开发机首次启动：无主密令 → 需初始化向导。"""
    cfg = cfg if cfg is not None else load()
    return is_owner(cfg) and not str(cfg.get("admin", {}).get("pwd") or "")


def needs_client_activate(cfg: dict = None) -> bool:
    """客户机首次启动：client 角色且无凭证（config 授权或独立凭证）→ 需激活。

    已有独立凭证即视为已激活——即使 config.json 被软件更新覆盖也不会再弹激活窗。
    """
    cfg = cfg if cfg is not None else load()
    if is_owner(cfg):
        return False
    if load_activation():
        return False
    return not str(cfg.get("license", {}).get("token") or "")


def initialize(admin_pwd: str, login_pwd: str, expire_years: int = 10) -> dict:
    """开发机初始化：设主密令/恢复码/登录密令，并给自己签长期授权。"""
    cfg = load()
    recovery = gen_recovery()
    cfg["role"] = "owner"
    cfg["admin"] = {"pwd": obfuscate(admin_pwd), "recovery": obfuscate(recovery)}
    cfg["passcode"] = obfuscate(login_pwd)
    cfg.setdefault("sign_salt", obfuscate(uuid.uuid4().hex))
    # 给自己签长期授权（默认10年）
    exp = "%04d-%s" % (int(time.strftime("%Y")) + expire_years, time.strftime("%m-%d"))
    token, payload = _issue_token("开发者本机", exp, cfg, machine_code())
    rec = {
        "label": "开发者本机", "machine": machine_code(),
        "expire": exp, "token": token, "issued_at": now_str(),
        "activated_at": now_str(), "activated_machines": [machine_code()],
    }
    cfg["clients"] = [rec]
    cfg["license"] = {"token": token, "label": rec["label"], "expire": exp,
                      "activated_machines": [machine_code()], "activated_at": now_str()}
    save(cfg)
    # 同步写独立激活凭证（DPAPI）：owner 与客户机同等享受抗更新 + 防转发
    save_activation("开发者本机", machine_code())
    return {"recovery": recovery, "token": token, "expire": exp, "machine": machine_code()}


# ---------------- 主密令 / 恢复码 ----------------
def valid_admin(pwd: str, cfg: dict = None) -> bool:
    cfg = cfg if cfg is not None else load()
    return bool(pwd) and deobfuscate(str(cfg.get("admin", {}).get("pwd") or "")) == pwd


def valid_recovery(code: str, cfg: dict = None) -> bool:
    cfg = cfg if cfg is not None else load()
    return bool(code) and deobfuscate(
        str(cfg.get("admin", {}).get("recovery") or "")).replace("-", "").upper() == \
        str(code).replace("-", "").upper()


def get_recovery(cfg: dict = None) -> str:
    cfg = cfg if cfg is not None else load()
    return deobfuscate(str(cfg.get("admin", {}).get("recovery") or ""))


def change_admin(old_pwd: str, new_pwd: str) -> tuple:
    cfg = load()
    if not valid_admin(old_pwd, cfg):
        return False, "当前主密令不正确"
    if len(str(new_pwd)) < 3:
        return False, "新主密令至少 3 个字符"
    cfg["admin"]["pwd"] = obfuscate(new_pwd)
    return (True, "主密令已修改") if save(cfg) else (False, "配置写入失败")


def reset_admin_by_recovery(recovery: str, new_pwd: str) -> tuple:
    cfg = load()
    if not valid_recovery(recovery, cfg):
        return False, "恢复码不正确"
    if len(str(new_pwd)) < 3:
        return False, "新主密令至少 3 个字符"
    cfg["admin"]["pwd"] = obfuscate(new_pwd)
    # 恢复码一次性：重置后换新恢复码，旧码作废（安全）
    cfg["admin"]["recovery"] = obfuscate(gen_recovery())
    save(cfg)
    return True, "主密令已重置；恢复码已更新，请抄下新恢复码"


# ---------------- 登录密令 ----------------
def valid_login(pwd: str, cfg: dict = None) -> bool:
    cfg = cfg if cfg is not None else load()
    return bool(pwd) and deobfuscate(str(cfg.get("passcode") or "")) == pwd


def set_login(pwd: str) -> tuple:
    if len(str(pwd)) < 3:
        return False, "登录密令至少 3 个字符"
    cfg = load()
    cfg["passcode"] = obfuscate(pwd)
    return (True, "登录密令已更新") if save(cfg) else (False, "配置写入失败")


# ---------------- 授权码签发 / 验签 ----------------
def _issue_token(label: str, expire: str, cfg: dict, bind_machine: str = "") -> tuple:
    payload = {"l": str(label), "e": str(expire),
               "mc": str(bind_machine or "").replace("-", "").upper(),
               "n": uuid.uuid4().hex[:8]}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    b64 = _b64u_encode(raw)
    sig = hmac.new(_sign_salt(cfg), b64.encode("ascii"), hashlib.sha256).hexdigest()[:12].upper()
    return "%s-%s-%s" % (TOKEN_PREFIX, b64, sig), payload


def issue_token(label: str, expire: str, bind_machine: str = "", note: str = "") -> tuple:
    """签发授权码（管理后台调用，调用方需先校验主密令）。

    bind_machine 为客户的机器码（客户首次启动激活页可见，发给开发者）。
    绑定后该授权码只能在对应机器激活，天然一机一码；留空则不绑机器
    （不推荐，仅用于测试或临时授权）。
    """
    cfg = load()
    label = str(label or "").strip() or "未命名客户"
    expire = str(expire or "").strip()
    if not _date_ok(expire):
        return False, "到期日格式应为 YYYY-MM-DD 且不能早于今天", None
    token, payload = _issue_token(label, expire, cfg, bind_machine)
    rec = {"label": label, "machine": str(bind_machine or "").strip(),
           "expire": expire, "token": token, "issued_at": now_str(),
           "activated_at": "", "activated_machines": [], "note": str(note or "")}
    cfg.setdefault("clients", []).append(rec)
    if not save(cfg):
        return False, "配置写入失败", None
    return True, "授权码已签发", {"token": token, "label": label,
                                 "expire": expire, "bind_machine": bind_machine,
                                 "record": rec}


def gen_random_code(note: str = "", bind_machine: str = "") -> tuple:
    """主机一键随机生成「永久激活码」。

    无需客户先发机器码、无需手填到期日——点一下即生成一枚永久有效的激活码。
    激活码是一次性付费凭证：客户激活一次后本机永久记住，不再重复激活。
    bind_machine 留空则任意电脑可用；填了则只绑该机器（一机一码）。

    返回 (ok, msg, info)，info 含 token/label/expire/record。
    """
    cfg = load()
    expire = PERMANENT_EXPIRE
    seq = len(cfg.get("clients") or []) + 1
    label = "随机码-%02d" % seq
    ok, msg, info = issue_token(label, expire, bind_machine, note)
    if not ok:
        return False, msg, None
    return True, "永久激活码已生成（激活后终身使用）", {
        "token": info["token"], "label": label, "expire": expire,
        "bind_machine": bind_machine, "record": info["record"]}


def verify_token(token: str, cfg: dict = None) -> tuple:
    """校验授权码：签名 + 到期。返回 (是否有效, 说明, payload)。"""
    cfg = cfg if cfg is not None else load()
    token = str(token or "").strip()
    parts = token.split("-")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        return False, "授权码格式不正确", None
    _pfx, b64, sig = parts
    expect = hmac.new(_sign_salt(cfg), b64.encode("ascii"), hashlib.sha256).hexdigest()[:12].upper()
    if not hmac.compare_digest(expect, sig.upper()):
        return False, "授权码签名无效（可能被篡改或复制不全）", None
    try:
        payload = json.loads(_b64u_decode(b64).decode("utf-8"))
    except Exception:
        return False, "授权码内容损坏", None
    if not _date_ok(str(payload.get("e") or "")):
        return False, "该授权已于 %s 到期" % payload.get("e"), payload
    return True, "授权码有效", payload


def activate(token: str, login_pwd: str = "") -> tuple:
    """客户机激活：验签 → 机器码绑定校验 → 写 license。

    授权码由开发者绑定客户机器码签发；复制授权码到其他机器会因机器码
    不匹配被拒，实现离线一机一码。客户版配置无台账也能独立激活。
    """
    cfg = load()
    ok, msg, payload = verify_token(token, cfg)
    if not ok:
        return False, msg
    mc = machine_code()
    bound = str(payload.get("mc") or "").replace("-", "")
    if bound and bound != mc.replace("-", ""):
        return False, "该授权码绑定其他设备（授权 %s / 本机 %s）" % (bound, mc)
    # 写 config（保留旧字段兼容）＋ 独立凭证（抗更新 + DPAPI 防转发）
    # 凭证始终绑定当前机器指纹（即使激活码本身没绑机器）——转发文件夹到别的
    # 电脑会因硬件指纹不符 + DPAPI 解不开而被拒。
    bind = str(payload.get("mc") or "") or mc
    cfg["license"] = {"token": str(token).strip(), "label": payload.get("l"),
                      "expire": payload.get("e"), "activated_machines": [mc],
                      "activated_at": now_str()}
    if login_pwd:
        cfg["passcode"] = obfuscate(login_pwd)
    if not save(cfg):
        return False, "配置写入失败"
    if not save_activation(payload.get("l") or "客户", bind):
        return False, "激活凭证写入失败"
    return True, "已永久激活：%s（终身使用，无需再次激活）" % payload.get("l")


def check_access(cfg: dict = None) -> tuple:
    """登录放行前检查本机授权。

    优先用独立凭证 activation.json：永久有效、不依赖 config、不存明文码。
    凭证不存在时回退读 config.license（兼容旧版已激活用户）。
    """
    cfg = cfg if cfg is not None else load()
    mc = machine_code()
    # 1) 独立凭证（首选）：验签已在 load_activation 内完成
    act = load_activation()
    if act:
        bound = str(act.get("machine") or "").replace("-", "")
        if bound and bound != mc.replace("-", ""):
            return False, "授权绑定的是其他设备（本机 %s）" % mc
        return True, "永久授权有效（%s）" % act.get("label")
    # 凭证文件存在但解不开/验签失败 → 明确拒绝，绝不回退到 config 里的明文 token。
    # 否则转发者把整个文件夹复制到别的机器，DPAPI 解不开仍能凭 config 放行。
    if ACTIVATION_FILE.exists():
        return False, "激活凭证与本机不匹配（工具文件夹可能从其他电脑复制而来）"
    # 2) 回退：旧版 config.license（仅当确实没有凭证文件，兼容老用户）
    lic = cfg.get("license") or {}
    token = str(lic.get("token") or "")
    if not token:
        return False, "尚未激活，请输入激活码"
    ok, msg, payload = verify_token(token, cfg)
    if not ok:
        return False, msg
    machines = [str(x) for x in (lic.get("activated_machines") or [])]
    if mc not in machines:
        return False, "授权绑定的是其他设备（本机 %s）" % mc
    exp = str(lic.get("expire") or payload.get("e") or "")
    if not _date_ok(exp):
        return False, "授权已于 %s 到期，请联系管理员续费" % exp
    return True, "授权有效（到期 %s）" % exp


def rebind_current_machine(label: str = "") -> tuple:
    """重绑本机激活（管理后台自救入口，需先过主密令）。

    用途：硬件指纹算法升级 / 换硬件 / 重装系统后，本机指纹变化导致
    check_access 误判「其他设备」。一键把 config.license、台账记录、
    独立凭证全部重绑到当前指纹，避免用户被自己锁在工具外面。
    """
    cfg = load()
    mc = machine_code()
    lic = cfg.get("license") or {}
    if not str(lic.get("token") or ""):
        return False, "本机没有已签发的授权，无需重绑"
    lic["activated_machines"] = [mc]
    lic["activated_at"] = now_str()
    cfg["license"] = lic
    for c in (cfg.get("clients") or []):
        if str(c.get("token") or "") == str(lic.get("token") or ""):
            c["machine"] = mc
            c["activated_machines"] = [mc]
            c["activated_at"] = now_str()
            if label:
                c["label"] = str(label)
            break
    if not save(cfg):
        return False, "配置写入失败"
    lab = str(label or lic.get("label") or "开发者本机")
    if not save_activation(lab, mc):
        return False, "激活凭证写入失败"
    return True, "已重绑本机激活：%s（%s）" % (lab, mc)


def revoke_token(token: str) -> tuple:
    """停用某条授权（从台账移除 token 并清本机 license 若为它）。"""
    cfg = load()
    t = str(token or "").strip()
    before = len(cfg.get("clients") or [])
    cfg["clients"] = [c for c in (cfg.get("clients") or [])
                      if str(c.get("token") or "") != t]
    if len(cfg["clients"]) == before:
        return False, "台账中未找到该授权"
    if str((cfg.get("license") or {}).get("token") or "") == t:
        cfg["license"] = {}
        clear_activation()  # 同时清独立凭证，避免停用后仍被凭证放行
    return (True, "授权已停用") if save(cfg) else (False, "配置写入失败")


# ---------------- 台账 / 导出 ----------------
def list_clients(cfg: dict = None) -> list:
    cfg = cfg if cfg is not None else load()
    out = []
    for c in (cfg.get("clients") or []):
        machines = [str(x) for x in (c.get("activated_machines") or [])]
        if not _date_ok(str(c.get("expire") or "")):
            status = "已到期"
        elif machines:
            status = "已激活"
        else:
            status = "待激活"
        out.append({
            "label": str(c.get("label") or ""),
            "machine": "、".join(machines) or "-",
            "machine_limit": int(c.get("machine_limit") or 1),
            "expire": str(c.get("expire") or ""),
            "token": str(c.get("token") or ""),
            "issued_at": str(c.get("issued_at") or ""),
            "activated_at": str(c.get("activated_at") or "-"),
            "note": str(c.get("note") or ""),
            "status": status,
        })
    return out


def export_csv(path: str) -> tuple:
    rows = list_clients()
    try:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["客户", "状态", "绑定机器码", "设备上限", "到期日",
                        "授权码", "签发时间", "激活时间", "备注"])
            for r in rows:
                w.writerow([r["label"], r["status"], r["machine"], r["machine_limit"],
                            r["expire"], r["token"], r["issued_at"],
                            r["activated_at"], r["note"]])
        return True, "已导出 %d 条记录" % len(rows)
    except Exception as exc:
        return False, "导出失败：%s" % exc


def export_client_config(path: str) -> tuple:
    """导出客户版配置（不含主密令/恢复码/台账/登录密令/本机授权）。"""
    cfg = load()
    clean = {"role": "client", "output_dir": str(cfg.get("output_dir") or ""),
             "sign_salt": str(cfg.get("sign_salt") or ""),
             "license": {}, "clients": [], "passcode": "", "admin": {}}
    try:
        Path(path).write_text(json.dumps(clean, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        return True, "客户版配置已导出（首次启动需输入授权码激活）"
    except Exception as exc:
        return False, "导出失败：%s" % exc


def customer_set_login(pwd: str) -> tuple:
    """客户激活时设置登录密令。"""
    return set_login(pwd)
