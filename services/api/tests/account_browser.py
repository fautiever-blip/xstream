"""Optional browser smoke test. Run after npm run build with Python Playwright."""
import subprocess, shutil
import os, secrets, tempfile, threading, time, socket
from pathlib import Path
import httpx, uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright
from xstream.main import create_app

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    pwd = secrets.token_hex(16)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
    if not shutil.which("openssl"):
        os.environ["OPENSSL_CONF"] = "C:/Program Files/Git/mingw64/etc/ssl/openssl.cnf"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(base / "key"),
            "-out",
            str(base / "cert"),
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    origin = "https://localhost:" + str(sock.getsockname()[1])
    os.environ.update(
        XSTREAM_BOOTSTRAP_USERNAME="viewer", XSTREAM_BOOTSTRAP_PASSWORD=pwd, XSTREAM_PWA_ORIGIN=origin
    )
    app = create_app(base / "catalog", base / "state")
    app.mount("/", StaticFiles(directory="../../apps/pwa/dist", html=True))
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="error", ssl_certfile=str(base / "cert"), ssl_keyfile=str(base / "key"))
    )
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(
            ignore_https_errors=True, viewport={"width": 390, "height": 844}, service_workers="block"
        )
        page = ctx.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(origin + "/#/registro")
        page.locator("[name=username]").fill("testuser")
        page.locator("[name=password]").fill(pwd)
        page.locator("[name=confirm]").fill(pwd)
        page.get_by_role("button", name="Registrarme").click()
        page.get_by_text("Registro recibido").wait_for()
        page.goto(origin + "/#/ver/one")
        page.get_by_role("heading", name="Iniciar sesión").wait_for()
        page.locator("[name=username]").fill("viewer")
        page.locator("[name=password]").fill(pwd)
        page.get_by_role("button", name="Entrar", exact=True).click()
        page.locator(".identity").wait_for(state="detached")
        api = origin + "/api/v1/roku-links"
        link = httpx.post(api + "?platform=android-tv", verify=False).json()
        # Exercise the actual camera decoder with a synthetic webcam showing the server PNG.
        page.evaluate(
            """async src=>{
            const img=new Image();img.src=src;await img.decode();
            navigator.mediaDevices.getUserMedia=async()=>{
              const c=document.createElement('canvas');
              c.width=c.height=600;
              const paint=()=>c.getContext('2d').drawImage(img,0,0,600,600);
              paint();const media=c.captureStream(10);
              const timer=setInterval(()=>{if(!media.active)clearInterval(timer);else paint()},100);
              return media;
            };
        }""",
            api + "/" + link["code"] + "/qr.png",
        )
        page.goto(origin + "/#/escanear")
        page.get_by_role("button", name="Autorizar Android TV").click()
        page.get_by_text("Televisor autorizado").wait_for()
        poll = api + "/" + link["code"] + "/poll"
        assert httpx.post(poll, verify=False, json={"claim": link["claim"]}).json()["state"] == "linked"
        assert httpx.post(poll, verify=False, json={"claim": link["claim"]}).status_code == 410
        page.get_by_text("Ver dispositivos").click()
        page.get_by_text("Desvincular").click()
        page.get_by_role("button", name="Confirmar").click()
        page.get_by_text("Aún no has vinculado un televisor.").wait_for()
        page.get_by_role("button", name="Cerrar sesión").click()
        page.get_by_role("heading", name="Iniciar sesión").wait_for()
        for width, height in [(390, 844), (1280, 800)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.locator(".idIntro h1").bounding_box()["y"] >= 60
            assert page.locator(".idPanel").evaluate("(e)=>e.getBoundingClientRect().right<=innerWidth")
            if os.getenv("XSTREAM_QA_DIR"):
                page.screenshot(path=os.environ["XSTREAM_QA_DIR"] + f"/login-{width}.png")
        assert not errors, errors
        browser.close()
        print("Browser account and link flow OK")
    server.should_exit = True
    t.join(3)
