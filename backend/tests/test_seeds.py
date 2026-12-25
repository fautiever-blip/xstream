"""Las semillas se renuevan aparte: abrir un título no espera a GitHub. Sin red."""

import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from vendor import portal_client as portal


def seeds(name, count=6, hours=4):
    return [{"userId": f"{name}{i}", "exp": time.time() + hours * 3600} for i in range(count)]


class Seeds(unittest.TestCase):
    def setUp(self):
        self.file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "seeds.json"
        self.enterContext(patch.object(portal, "SEEDS_FILE", str(self.file)))
        self.enterContext(patch.object(portal, "_seeds_keeper", None))
        self.online, self.downloads = seeds("nueva"), 0
        self.enterContext(patch.object(portal._PORTAL, "open", self.download))
        self.enterContext(redirect_stdout(io.StringIO()))

    def download(self, url, timeout=None):
        self.downloads += 1
        if self.online is None:
            raise OSError("GitHub no responde")
        return io.BytesIO(json.dumps({"seeds": self.online}).encode())

    def save(self, items, age=0):
        self.file.write_text(json.dumps({"fetchedAt": time.time() - age, "seeds": items}))

    def keep(self, **timing):
        stop = portal.keep_seeds_fresh(**timing)
        self.addCleanup(portal._seeds_keeper.join, 5)
        self.addCleanup(stop.set)

    def until(self, ready):
        limit = time.monotonic() + 5
        while not ready():
            self.assertLess(time.monotonic(), limit)
            time.sleep(0.005)

    def names(self):
        return {s["userId"][:-1] for s in portal.load_seeds()}

    def test_scripts_without_the_keeper_renew_old_seeds(self):
        self.save(seeds("vieja"), age=7200)
        self.assertEqual((self.names(), self.downloads), ({"nueva"}, 1))
        self.assertEqual((self.names(), self.downloads), ({"nueva"}, 1))

    def test_nobody_waits_while_github_is_down(self):
        self.save(seeds("vieja"), age=7200)
        self.online = None
        self.keep()
        self.until(lambda: self.downloads)
        self.assertEqual((self.names(), self.downloads), ({"vieja"}, 1))

    def test_keeper_renews_at_start_and_again_when_due(self):
        self.save(seeds("vieja"), age=7200)
        self.keep(every=0.05)
        self.until(lambda: self.downloads >= 3)
        self.assertEqual(self.names(), {"nueva"})

    def test_keeper_leaves_recent_seeds_alone(self):
        self.save(seeds("vieja"), age=60)
        self.keep()
        time.sleep(0.05)
        self.assertEqual((self.names(), self.downloads), ({"vieja"}, 0))

    def test_keeper_retries_after_a_failure(self):
        self.save(seeds("vieja"), age=7200)
        self.online = None
        self.keep(retry=0.01)
        self.until(lambda: self.downloads >= 2)
        self.online = seeds("nueva")
        self.until(lambda: self.names() == {"nueva"})

    def test_almost_expired_seeds_are_renewed_at_once(self):
        self.save(seeds("vieja", hours=0))
        self.keep()
        self.assertEqual(self.names(), {"nueva"})

    def test_an_empty_download_does_not_erase_the_saved_ones(self):
        self.save(seeds("vieja"), age=60)
        self.online = []
        self.assertEqual(portal.load_seeds(force=True), [])
        self.assertEqual(self.names(), {"vieja"})

    def test_damaged_file_is_downloaded_again(self):
        self.file.write_text('{"fetchedAt": 1, "se')
        self.assertEqual(self.names(), {"nueva"})


if __name__ == "__main__":
    unittest.main()
