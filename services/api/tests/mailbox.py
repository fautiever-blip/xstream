"""Buzón de prueba: guarda lo que se habría enviado. Ninguna prueba manda correos de verdad."""
import json
import os
import re
from unittest.mock import patch

import httpx


class Mailbox:
    def __init__(self, test):
        self.sent, self.status = [], 200
        for patcher in (patch.dict(os.environ, {"XSTREAM_RESEND_KEY": "clave-de-prueba"}),
                        patch("xstream.mailer.httpx.post", self.post)):
            patcher.start()
            test.addCleanup(patcher.stop)

    def post(self, url, **kw):
        assert url == "https://api.resend.com/emails"
        json.dumps(kw["json"])
        self.sent.append(kw["json"])
        return httpx.Response(self.status)

    def code(self):
        return re.match(r"(\d{6})\n", self.sent[-1]["text"])[1]

    def subjects(self, to):
        return [m["subject"] for m in self.sent if m["to"] == [to]]
