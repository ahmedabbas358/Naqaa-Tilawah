import os
import sys
import tempfile
import unittest

_TMP_DIR = tempfile.mkdtemp(prefix="naqaa_test_")
os.environ["DB_PATH"] = os.path.join(_TMP_DIR, "test_bot.db")
os.environ["ML_WEIGHTS_PATH"] = os.path.join(_TMP_DIR, "test_weights.json")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from admin_panel import cmd_admin, handle_admin_callback, is_admin, run_ml_benchmark
from config import ADMIN_IDS
from database import db
from ml_engine import CompactMLP, ml_engine
from processor import PrayerProcessor


class TestAdminAndDatabase(unittest.TestCase):
    def test_owner_id_is_admin_and_silent_for_others(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock

        self.assertIn(1339627053, ADMIN_IDS)
        self.assertTrue(is_admin(1339627053))
        self.assertFalse(is_admin(999999999))

        # Non-admin calling /admin gets zero response (silent ignore)
        upd = MagicMock()
        upd.effective_user.id = 999999999
        upd.message.reply_text = AsyncMock()
        ctx = MagicMock()
        ctx.user_data = {}
        asyncio.run(cmd_admin(upd, ctx))
        upd.message.reply_text.assert_not_called()

        # Non-admin calling adm: callback gets zero alert/text
        q = MagicMock()
        q.from_user.id = 999999999
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        asyncio.run(handle_admin_callback(q, ctx))
        q.answer.assert_not_called()
        q.edit_message_text.assert_not_called()

        # Owner adds a dynamic admin -> now is_admin returns True, and revoking removes it
        db.set_user_role(888777, "admin")
        self.assertTrue(is_admin(888777))
        db.set_user_role(888777, "user")
        self.assertFalse(is_admin(888777))

    def test_user_management_and_settings(self):
        u = db.upsert_user(555001, username="tester", first_name="Ahmad")
        self.assertEqual(u["role"], "user")
        self.assertFalse(u["is_banned"])

        db.set_user_role(555001, "vip")
        db.set_user_limits(555001, 0, 20)
        db.update_user_settings(555001, {"quality": "medium", "remove_fatiha": False})
        u2 = db.get_user(555001)
        self.assertEqual(u2["role"], "vip")
        self.assertEqual(u2["custom_rate_sec"], 0)
        self.assertEqual(u2["daily_quota"], 20)
        self.assertEqual(u2["settings"]["quality"], "medium")
        self.assertFalse(u2["settings"]["remove_fatiha"])

        db.set_user_ban(555001, True, reason="spam")
        self.assertTrue(db.get_user(555001)["is_banned"])

        # Admin cannot be banned
        db.upsert_user(1339627053, username="owner")
        db.set_user_ban(1339627053, True)
        self.assertFalse(db.get_user(1339627053)["is_banned"])

    def test_live_bot_config_persistence(self):
        db.set_config("maintenance_mode", True)
        self.assertTrue(db.get_config("maintenance_mode"))
        db.set_config("maintenance_mode", False)
        self.assertFalse(db.get_config("maintenance_mode"))

    def test_owner_admin_redirects_to_unified_web_portal(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        from config import ADMIN_PANEL_URL

        upd = MagicMock()
        upd.effective_user.id = 1339627053
        upd.message.reply_text = AsyncMock()
        ctx = MagicMock()
        ctx.user_data = {}
        asyncio.run(cmd_admin(upd, ctx))

        upd.message.reply_text.assert_awaited_once()
        args, kwargs = upd.message.reply_text.await_args
        self.assertIn("بوابة الإدارة الموحدة", args[0])
        markup = kwargs["reply_markup"]
        urls = [btn.url for row in markup.inline_keyboard for btn in row if btn.url]
        self.assertIn(ADMIN_PANEL_URL, urls)

    def test_telegram_user_redeems_unified_pro_license(self):
        db.upsert_user(777888, username="pro_qari", first_name="Salim")
        db._exec(
            """
            INSERT INTO license_keys (key_code, plan_name, duration_days, max_devices, redeemed_count, redeemed_users_json, note, active, created_at)
            VALUES ('NQ-PRO-TEST-BOT1', 'Pro', 30, 2, 0, '[]', 'bot test', 1, 1000.0)
            """
        )
        updated, err = db.redeem_license_key("nq-pro-test-bot1", 777888)
        self.assertEqual(err, "")
        self.assertIsNotNone(updated)
        self.assertEqual(updated["role"], "vip")
        self.assertTrue(updated["is_pro"])


class TestMLEngineAndTraining(unittest.TestCase):
    def test_mlp_fits_nonlinear_boundary(self):
        mlp = CompactMLP(input_dim=2, hidden_dim=8, seed=1)
        X = [[0.0, 0.0], [0.0, 1.0], [1.0, 0.0], [1.0, 1.0]] * 8
        y = [0, 1, 1, 0] * 8  # XOR
        mlp.fit(X, y, epochs=250, lr=0.05, l2=1e-4, seed=1)
        metrics = mlp.evaluate(X, y)
        self.assertEqual(metrics["accuracy"], 1.0)

    def test_bootstrap_metrics_and_retrain_with_feedback(self):
        summary = ml_engine.get_summary()
        self.assertGreaterEqual(summary["metrics"]["transition"]["f1"], 0.85)
        self.assertGreaterEqual(summary["metrics"]["rakah_boundary"]["f1"], 0.85)
        self.assertGreaterEqual(summary["metrics"]["fatiha_split"]["f1"], 0.85)

        # Simulate a job + AI teacher distillation + user feedback
        snapshot = {
            "islands": [
                {"start_ms": 0, "end_ms": 1200, "dur_ms": 1200, "features": [0.7, 0.0, 0.5, 0.0, 0.2, 0.3, 0.65, 0.3, 1.0, 0.0, 0.0], "predicted_transition": True},
                {"start_ms": 1800, "end_ms": 22000, "dur_ms": 20200, "features": [3.0, 0.5, 0.8, 0.0, 0.1, 0.4, 0.2, 0.1, 0.0, 0.0, 0.0], "predicted_transition": False},
            ],
            "fatiha_gaps": [
                {"g_start": 22000, "g_end": 23400, "gap_dur": 1400, "t_rel": 20900, "features": [0.7, 0.35, 0.87, 0.5, 0.8, 0.3, 0.4, 0.0, 1.0], "chosen": True},
            ],
            "boundaries": [],
        }
        db.log_job("job_test_1", 1339627053, "merged", title="test", duration_sec=60.0, rakahs_detected=1, engine_used="hybrid_ai", features_snapshot=snapshot)
        ml_engine.record_teacher_from_job("job_test_1", snapshot, [(1800, 22700)], [(22700, 50000)])
        added = ml_engine.learn_from_feedback("job_test_1", "good")
        self.assertGreater(added, 0)

        rep = ml_engine.retrain(force_promote=False)
        self.assertTrue(all(v["promoted"] for v in rep.values()))
        self.assertGreater(rep["transition"]["real_samples"], 0)

    def test_good_feedback_skips_inconsistent_all_zero_multi_rakah_snapshot(self):
        bad_snap = {
            "islands": [
                {"start_ms": 0, "end_ms": 30000, "dur_ms": 30000, "features": [3.4, 0.0, 0.5, 0.0, 0.1, 0.3, 0.1, 0.0, 1.0, 0.0, 0.0], "predicted_transition": False},
            ],
            "fatiha_gaps": [
                {"g_start": 30000, "g_end": 31200, "gap_dur": 1200, "t_rel": 30600, "features": [1.0, 0.1, 0.78, 0.5, 0.9, 0.3, 0.4, 0.0, 1.0], "chosen": True},
            ],
            "boundaries": [
                {"prev_end": 80000, "cur_start": 84000, "features": [1.6, 0.16, 1.0, 1.4, 4.3, 0.0], "chosen": False},
            ],
        }
        db.log_job("job_legacy_0", 1339627053, "merged", title="legacy", duration_sec=120.0, rakahs_detected=2, engine_used="ml_acoustic", features_snapshot=bad_snap)
        added = ml_engine.learn_from_feedback("job_legacy_0", "good")
        # Only fatiha_split is kept; inconsistent all-0 transition & boundary rows are skipped
        self.assertEqual(added, 1)

    def test_ml_benchmark_suite_passes(self):
        results = run_ml_benchmark()
        self.assertEqual(len(results), 2)
        for r in results:
            self.assertTrue(r["ok"], f"Benchmark failed: {r}")

    def test_reset_to_bootstrap_clear_experiences(self):
        db.add_ml_experiences([
            ("transition", 1, [1.0, 1.5, 1.5, -0.3, 0.0, 0.2, 0.8, 0.5, 0.0, 0.0, 1.0], "user_feedback", 2.0, "rst_j1"),
        ])
        self.assertGreater(db.count_ml_experiences(), 0)
        ml_engine.reset_to_bootstrap(clear_experiences=False)
        self.assertGreater(db.count_ml_experiences(), 0)
        ml_engine.reset_to_bootstrap(clear_experiences=True)
        self.assertEqual(db.count_ml_experiences(), 0)
        self.assertEqual(ml_engine.version, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
