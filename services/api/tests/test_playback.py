import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from xstream.main import create_app


class Security(TestCase):
    def test_web_and_tv_sessions(self):
        with TemporaryDirectory() as path, patch.dict(
            os.environ,
            {
                "XSTREAM_BOOTSTRAP_USERNAME": "viewer",
                "XSTREAM_BOOTSTRAP_PASSWORD": "example-not-public",
            },
        ):
            with TestClient(
                create_app(Path(path) / "missing", Path(path) / "state"), base_url="https://testserver"
            ) as c:

                def origin(req):
                    if req.url.path.startswith("/api/play/"):
                        return httpx.Response(
                            200, json={"sessionId": "internal", "hlsH264": "/hls_h264/internal.m3u8"}
                        )
                    if req.url.path.endswith(".ts"):
                        return httpx.Response(200, content=b"transport")
                    return httpx.Response(200, text="#EXTM3U\n/seg_h264/internal/0.ts\n")

                c.app.state.upstream._transport = httpx.MockTransport(origin)
                api = "/api/v1/"

                def post(path, body={}, token=""):
                    return c.post(
                        api + path, json=body, headers={"Authorization": "Bearer " + token} if token else {}
                    )

                assert post("playback/one").status_code == 401
                assert c.get("/hls_h264/internal.m3u8").status_code == 401
                assert (
                    post(
                        "accounts/login", {"username": "viewer", "password": "example-not-public"}
                    ).status_code
                    == 200
                )
                assert (
                    c.post(api + "accounts/logout", headers={"Origin": "https://example.invalid"}).status_code
                    == 403
                )
                web = post("playback/one").json()["hlsH264"]
                assert c.get(web).status_code == 200
                pair = post("roku-links?platform=android-tv").json()
                path = "roku-links/" + pair["code"]
                assert c.get(api + path).json()["platform"] == "android-tv"
                assert post(path + "/approve").status_code == 200
                assert post(path + "/poll", {"claim": "X" * 48}).status_code == 410
                key = post(path + "/poll", {"claim": pair["claim"]}).json()["token"]
                tv = post("playback/one", token=key).json()["hlsH264"]
                auth = {"Authorization": "Bearer " + key}
                assert c.get(tv).status_code == 401
                # Un solo audio: la primera respuesta ya es la lista de segmentos.
                segment = c.get(tv, headers=auth).text.splitlines()[-1]
                playlist = segment.rsplit("/", 1)[0] + "/index.m3u8"
                assert c.get(playlist, headers=auth).text == c.get(tv, headers=auth).text
                assert c.get(segment, headers=auth).content == b"transport"
                for url in (tv, playlist, segment):
                    assert c.get(url).status_code == 401
                assert post("tv/change", {"kind": "pref", "value": "11"}, key).status_code == 200
                assert post("tv/view", {"page": "0814"}, key).json()["prefs"][1] == "1"
                device = c.get(api + "accounts/devices").json()["items"][0]
                assert device["platform"] == "android-tv"
                assert post(f"accounts/devices/{device['id']}/revoke").status_code == 200
                assert c.get(segment, headers=auth).status_code == 401
                assert post("playback/one", token=key).status_code == 401
                pair = post("roku-links").json()
                path = "roku-links/" + pair["code"]
                assert post(path + "/approve").status_code == 200
                linked = post(path + "/poll", {"claim": pair["claim"]}).json()
                auth = {"Authorization": "Bearer " + linked["token"]}
                playlist = post("playback/one", token=linked["token"]).json()["hlsH264"]
                assert c.get(playlist, headers=auth).status_code == 200
                with c.app.state.store.db() as db:
                    seconds = db.execute("SELECT token_expires-unixepoch() FROM devices WHERE platform='roku'").fetchone()[0]
                    assert 30 * 86400 - 10 <= seconds <= 30 * 86400
                    db.execute("UPDATE devices SET token_expires=unixepoch()-1 WHERE platform='roku'")
                assert c.get(playlist, headers=auth).status_code == 401
                assert post("playback/one", token=linked["token"]).status_code == 401
                assert not c.get(api + "accounts/devices").json()["items"]
                post("accounts/logout")
                assert c.get(web).status_code == 401
