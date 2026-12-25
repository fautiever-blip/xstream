"""Cliente PortalCore (adaptado del backend viejo, sin cambios en el protocolo).

Copia adaptada de ``xuper_api/portal_client.py``. Mantiene intactos el cifrado
3DES, los hosts, la gestión de semillas anónimas y el login/renovación VIP. Solo
se parametrizan las rutas de los archivos sensibles (``vip_session.json`` y
``seeds_cache.json``) para poder vivir en ``backend/data/private/``.

No compartir ``vip_session.json`` ni este archivo fuera del entorno local.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid

from Crypto.Cipher import DES3

KEY_HEX = "db5ddfdb869cff5e1beffe1cd37fdadb4f7fdfcdde69dd5b"
KEY = bytes.fromhex(KEY_HEX)
FIXED_RESERVE1 = "583442714b345572434a4d5769637461545a735936413d3d"
FIXED_DRM_ID = "0iSGEyv2EqiS/nqI/I3hqdu12irw5Q3/uqrWvRFx9bM="
CLIENT_META_SALT = "213f24ac-14b7-4c03-a209-383ead1b014f"
HOSTS = [
    "edastu.udigkkrc.com",
    "brkhzs.udigkkrc.com",
    "mptec.dhkrxuzcy.com",
    "ftmrmy.jdfey0cd.com",
    "fuxok.nguvmqhpk.com",
    "eajmnp.hcgv1dt8.com",
    "hinumz.a878kkoyc.com",
    "krdwvd.swcaw7qx.com",
    "osuhk.m3x8o50te.com",
    "oogoy.f30c96w8.com",
]
SEED_URL = "https://raw.githubusercontent.com/cristianco7/XUPER-HYDRA-PORT-WEBOS/seeds/seeds.json"
SSL_CTX = ssl.create_default_context()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Preserve platform certificate and hostname verification. Never forward portal
# credentials to another location or downgrade the connection on a redirect.
_PORTAL = urllib.request.build_opener(
    _NoRedirect(), urllib.request.HTTPSHandler(context=SSL_CTX)
)

# Rutas por defecto (sobreescribibles con configure()).
SEEDS_FILE = os.environ.get("XSTREAM_SEEDS_CACHE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "seeds_cache.json"
)
VIP_FILE = os.environ.get("XSTREAM_VIP_SESSION") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "vip_session.json"
)

# Optional provider defaults are mounted by systemd, never included in source.
def _provider_defaults():
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    if directory:
        try:
            with open(os.path.join(directory, "provider.json"), encoding="utf-8") as stream:
                return json.load(stream)
        except FileNotFoundError:
            pass
    return {}


_defaults = _provider_defaults()
VIP_DEFAULT_EMAIL = _defaults.get("VIP_DEFAULT_EMAIL", "")
VIP_DEFAULT_PASSWORD = _defaults.get("VIP_DEFAULT_PASSWORD", "")
VIP_DEFAULT_SN = _defaults.get("VIP_DEFAULT_SN", "")
VIP_DEFAULT_USER_ID = _defaults.get("VIP_DEFAULT_USER_ID", "")
del _defaults

_vip_lock = threading.RLock()
_vip_cache: dict = {"at": 0.0, "session": None, "jwtExp": 0}


def configure(vip_file: str | None = None, seeds_file: str | None = None) -> None:
    """Sobrescribe las rutas de los archivos sensibles (antes de su primer uso)."""
    global VIP_FILE, SEEDS_FILE
    if vip_file:
        VIP_FILE = str(vip_file)
    if seeds_file:
        SEEDS_FILE = str(seeds_file)


def encrypt_body(obj: dict) -> str:
    plain = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pad = 8 - len(plain) % 8
    data = plain + bytes([pad]) * pad
    ct = DES3.new(KEY, DES3.MODE_ECB).encrypt(data)
    b64 = base64.b64encode(ct).decode("ascii")
    return b64.encode("ascii").hex()


def decrypt_blob(wire: str) -> str:
    b64 = bytes.fromhex(wire).decode("ascii")
    ct = base64.b64decode(b64)
    pt = DES3.new(KEY, DES3.MODE_ECB).decrypt(ct)
    pad = pt[-1]
    if 1 <= pad <= 8:
        pt = pt[:-pad]
    return pt.decode("utf-8")


SEEDS_MAX_AGE = 1800
_seeds_keeper: threading.Thread | None = None


def _saved_seeds(now: float) -> tuple[float, list]:
    """Fecha de descarga y semillas guardadas que aún no caducan."""
    try:
        with open(SEEDS_FILE, encoding="utf-8") as f:
            o = json.load(f)
        return float(o.get("fetchedAt", 0)), [s for s in o.get("seeds", []) if int(s.get("exp", 0)) > now + 60]
    except Exception:
        return 0.0, []


def _fetch_seeds() -> list:
    now = time.time()
    with _PORTAL.open(SEED_URL, timeout=20) as r:
        o = json.loads(r.read().decode("utf-8"))
    seeds = [s for s in o.get("seeds", []) if int(s.get("exp", 0)) > now + 60]
    if seeds:
        # Otros hilos leen este archivo: nunca deben verlo a medias.
        tmp = f"{SEEDS_FILE}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"fetchedAt": now, "seeds": seeds}, f)
        os.replace(tmp, SEEDS_FILE)
    return seeds


def load_seeds(force: bool = False) -> list:
    if not force:
        now = time.time()
        fetched, fresh = _saved_seeds(now)
        # Con el refresco en marcha basta con que no caduquen: nadie espera a la descarga.
        kept = _seeds_keeper is not None and _seeds_keeper.is_alive()
        if len(fresh) >= 5 and (kept or now - fetched < SEEDS_MAX_AGE):
            return fresh
    try:
        return _fetch_seeds()
    except Exception:
        if os.path.exists(SEEDS_FILE):
            now = time.time()
            with open(SEEDS_FILE, encoding="utf-8") as f:
                return [s for s in json.load(f).get("seeds", []) if int(s.get("exp", 0)) > now]
        raise


def keep_seeds_fresh(every: float = 1500.0, retry: float = 60.0) -> threading.Event:
    """Renueva las semillas en un hilo aparte hasta que se active el evento devuelto."""
    global _seeds_keeper
    stop = threading.Event()

    def run():
        delay = retry
        while True:
            wait = _saved_seeds(time.time())[0] + every - time.time()
            if wait <= 0:
                try:
                    if not _fetch_seeds():
                        raise RuntimeError("lista vacía")
                    wait, delay = every, retry
                except Exception as e:  # noqa: BLE001 - se usan las guardadas y se reintenta
                    print(f"[seeds] no se pudieron renovar: {str(e)[:120]}", flush=True)
                    wait, delay = delay, min(delay * 2, 900.0)
            if stop.wait(wait):
                return

    _seeds_keeper = threading.Thread(target=run, name="xst-seeds", daemon=True)
    _seeds_keeper.start()
    return stop


class Session:
    def __init__(self, seed: dict, host: str | None = None):
        self.seed = seed
        self.host = host or HOSTS[0]
        self.userId = str(seed["userId"])
        self.userToken = seed["userToken"]
        self.sn = seed.get("sn", "")
        self.host_idx = HOSTS.index(self.host) if self.host in HOSTS else 0

    def base_fields(self) -> dict:
        return {
            "portalCode": "masnew",
            "userId": self.userId,
            "userToken": self.userToken,
            "loginType": "2",
            "appLanguage": "es",
            "hardwareInfo": "ranchu",
            "model": "sdk_gphone64_arm64",
            "product": "sdk_gphone64_arm64",
            "cpu": "arm64-v8a",
            "B29": "",
            "reserve1": FIXED_RESERVE1,
            "deviceToken": "",
            "drmId": FIXED_DRM_ID,
            "sdkVer": 33,
            "apkVersion": "49920",
            "sysVersion": "2024-12-06 10:43:45_33_13_",
            "appId": "com.android.msandroid",
            "sn": self.sn,
        }

    def call_raw(self, endpoint: str, fields: dict, timeout: int = 15, host: str | None = None):
        body = self.base_fields()
        body.update(fields)
        wire = encrypt_body(body)
        trace = str(uuid.uuid4())
        meta = hashlib.md5((trace + CLIENT_META_SALT).encode()).hexdigest()
        hosts = ([host] if host else [self.host] + [h for h in HOSTS if h != self.host])[:3]
        last = None
        for h in hosts:
            url = f"https://{h}/api/portalCore/{endpoint}"
            req = urllib.request.Request(
                url,
                data=wire.encode("ascii"),
                method="POST",
                headers={
                    "apk": "com.android.msandroid",
                    "apkVer": "49920",
                    "spkgVer": "2024-12-06 10:43:45_33_13_",
                    "X-Request-Trace": trace,
                    "X-Client-Meta": meta,
                    "User-Agent": "okhttp/3.12.12",
                    "Content-Type": "application/json;charset=utf-8",
                },
            )
            try:
                r = _PORTAL.open(req, timeout=min(float(timeout), 4.0))
                raw = r.read().decode("utf-8", "replace")
                o = json.loads(raw)
            except Exception as e:  # noqa: BLE001 - se rota de host
                last = e
                continue
            rc = str(o.get("returnCode"))
            if rc != "0":
                raise RuntimeError(f"{endpoint} -> {rc} {o.get('errorMessage')}")
            try:
                data = o.get("data")
                if isinstance(data, str) and data:
                    data = json.loads(decrypt_blob(data))
            except Exception as e:  # noqa: BLE001
                last = e
                continue
            self.host = h
            return data
        raise last

    def call(self, endpoint: str, fields: dict, **kw):
        return self.call_raw(endpoint, fields, **kw)


def _base_device_fields() -> dict:
    return {
        "loginType": "2",
        "appLanguage": "es",
        "hardwareInfo": "ranchu",
        "model": "sdk_gphone64_arm64",
        "product": "sdk_gphone64_arm64",
        "cpu": "arm64-v8a",
        "B29": "",
        "reserve1": FIXED_RESERVE1,
        "deviceToken": "",
        "drmId": FIXED_DRM_ID,
        "sdkVer": 33,
        "apkVersion": "49920",
        "sysVersion": "2024-12-06 10:43:45_33_13_",
        "appId": "com.android.msandroid",
        "sn": "",
    }


def call_no_session(endpoint: str, fields: dict, timeout: int = 20, host: str | None = None):
    body = _base_device_fields()
    body.update(fields)
    wire = encrypt_body(body)
    trace = str(uuid.uuid4())
    meta = hashlib.md5((trace + CLIENT_META_SALT).encode()).hexdigest()
    hosts = [host] if host else list(HOSTS)
    last = None
    for h in hosts:
        url = f"https://{h}/api/portalCore/{endpoint}"
        req = urllib.request.Request(
            url,
            data=wire.encode("ascii"),
            method="POST",
            headers={
                "apk": "com.android.msandroid",
                "apkVer": "49920",
                "spkgVer": "2024-12-06 10:43:45_33_13_",
                "X-Request-Trace": trace,
                "X-Client-Meta": meta,
                "User-Agent": "okhttp/3.12.12",
                "Content-Type": "application/json;charset=utf-8",
            },
        )
        try:
            r = _PORTAL.open(req, timeout=timeout)
            o = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            last = e
            continue
        rc = str(o.get("returnCode"))
        if rc != "0":
            raise RuntimeError(f"{endpoint} -> {rc} {o.get('errorMessage')}")
        try:
            data = o.get("data")
            if isinstance(data, str) and data:
                data = json.loads(decrypt_blob(data))
        except Exception as e:  # noqa: BLE001
            last = e
            continue
        return data
    raise last


def _load_vip_file() -> dict:
    try:
        with open(VIP_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_vip_file(obj: dict) -> None:
    try:
        tmp = VIP_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, VIP_FILE)
    except Exception as e:  # noqa: BLE001
        print("[vip] no se pudo guardar vip_session.json:", e, flush=True)


def _jwt_exp(token) -> int:
    try:
        parts = str(token or "").split(".")
        if len(parts) < 2:
            return 0
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        d = json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
        return int(d.get("exp") or 0)
    except Exception:
        return 0


def login_vip(timeout: int = 20) -> dict:
    saved = _load_vip_file()
    email = saved.get("email") or VIP_DEFAULT_EMAIL
    pwd = saved.get("password") or VIP_DEFAULT_PASSWORD
    sn = saved.get("sn") or VIP_DEFAULT_SN
    fields = {
        "accountType": "2",
        "userName": email,
        "password": pwd,
        "type": "1",
        "macAddr": "02:00:00:00:00:00",
        "areaCode": "",
        "verificationCode": "",
        "verificationToken": "",
        "matadata": "",
        "signdata": "",
        "channel": "default",
    }
    last = None
    for attempt in range(6):
        try:
            host = HOSTS[attempt % len(HOSTS)]
            res = call_no_session("v8/login", fields, timeout=timeout, host=host)
            if not isinstance(res, dict) or not res.get("userToken") or not res.get("userId"):
                raise RuntimeError("v8/login sin credenciales en la respuesta")
            data = {
                "email": email,
                "password": pwd,
                "sn": sn,
                "userId": str(res.get("userId")),
                "userToken": res.get("userToken"),
                "jwtToken": res.get("jwtToken") or "",
                "customer": res.get("customer"),
                "hasPay": res.get("hasPay"),
                "remainingDays": res.get("remainingDays"),
                "tips": res.get("tips"),
                "obtainedAt": int(time.time()),
                "host": host,
                "jwtExp": _jwt_exp(res.get("jwtToken")),
            }
            _save_vip_file(data)
            _vip_cache.update({"at": time.time(), "session": data, "jwtExp": data["jwtExp"]})
            print(
                f'[vip] sesión renovada: userId={data["userId"]} hasPay={data["hasPay"]} '
                f'remainingDays={data["remainingDays"]} host={host}',
                flush=True,
            )
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.5 * (attempt + 1))
    raise last


def get_vip_auth(force: bool = False, timeout: int = 20) -> dict:
    with _vip_lock:
        saved = _load_vip_file()
        now = time.time()
        tok = saved.get("userToken")
        jwt_exp = _jwt_exp(saved.get("jwtToken"))
        fresh_enough = bool(tok) and (
            (jwt_exp and jwt_exp > now + 300)
            or (not jwt_exp and now - float(saved.get("obtainedAt") or 0) < 10 * 3600)
        )
        if not force and fresh_enough:
            return saved
        return login_vip(timeout=timeout)


def vip_call(endpoint: str, fields: dict, timeout: int = 20, retry_auth: bool = True):
    last = None
    for attempt in range(2 if retry_auth else 1):
        auth = get_vip_auth(force=(attempt > 0), timeout=timeout)
        s = Session(
            {
                "userId": auth["userId"],
                "userToken": auth["userToken"],
                "sn": auth.get("sn") or VIP_DEFAULT_SN,
            }
        )
        try:
            return s.call(endpoint, fields, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            last = e
            msg = str(e)
            if retry_auth and any(
                k in msg for k in ("aaa100027", "aaa100028", "登录已过期", "未登录", "login")
            ):
                with _vip_lock:
                    _vip_cache["at"] = 0
                continue
            raise
    raise last


def vip_status() -> dict:
    saved = _load_vip_file()
    if not saved.get("userToken"):
        return {"ok": False}
    jwt_exp = _jwt_exp(saved.get("jwtToken"))
    email = str(saved.get("email") or "")
    if "@" in email:
        u, d = email.split("@", 1)
        masked = (u[:6] + "***@" + d) if len(u) > 6 else ("***@" + d)
    else:
        masked = ""
    return {
        "ok": True,
        "userId": saved.get("userId"),
        "email": masked,
        "hasPay": saved.get("hasPay"),
        "remainingDays": saved.get("remainingDays"),
        "customer": saved.get("customer"),
        "obtainedAt": saved.get("obtainedAt"),
        "tokenExpiresIn": max(0, int(jwt_exp - time.time())) if jwt_exp else None,
    }


if __name__ == "__main__":
    seeds = load_seeds()
    print("seeds", len(seeds), seeds[0])
    s = Session(seeds[0])
    print("vip", vip_status())
