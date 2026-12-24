from unittest import TestCase
from unittest.mock import patch

from app import resolver


class ResolverSeedSelectionTest(TestCase):
    def tearDown(self):
        with resolver._seed_lock:
            resolver._seed_cooldown.clear()
        resolver._seed_cursor = 0

    def test_strided_pick_escapes_contiguous_expired_block(self):
        # 100 valid seeds + 80 contiguous dead seeds at tail.
        seeds = [{"userId": str(i), "userToken": f"tok-{i}", "sn": f"sn-{i}"} for i in range(180)]
        resolver._seed_cursor = 100  # Start directly inside dead tail.
        picked = resolver._pick_seeds(seeds, 18)
        self.assertEqual(len(picked), 18)
        self.assertTrue(any(int(s["userId"]) < 100 for s in picked))

    def test_expired_error_marks_aaa100083_and_rotates(self):
        self.assertTrue(resolver._seed_is_expired(RuntimeError("v10/startPlayVOD -> aaa100083 您的账号已经在其他设备登录")))
        self.assertTrue(resolver._seed_is_expired(RuntimeError("v10/startPlayVOD -> aaa100027 登录已过期")))
        seeds = [{"userId": str(i), "userToken": f"t-{i}", "sn": f"s-{i}"} for i in range(20)]

        class FakeSession:
            def __init__(self, seed):
                self.uid = seed["userId"]

            def call(self, endpoint, fields, timeout=20):
                if int(self.uid) < 15:
                    raise RuntimeError("aaa100083 您的账号已经在其他设备登录")
                return {"ok": self.uid}

        with (
            patch("app.resolver.portal.load_seeds", return_value=seeds),
            patch("app.resolver.portal.Session", FakeSession),
        ):
            res = resolver.anon_call("v10/startPlayVOD", {})
            self.assertIn("ok", res)
