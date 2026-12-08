# -*- coding: utf-8 -*-
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_DIR))

import core
import server


class SuperPromptIsoTests(unittest.TestCase):
    def test_loads_bundled_pure_rules_and_excludes_user_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            (tpath / "references").mkdir()
            (tpath / "SKILL.md").write_text("# Pure Skill", encoding="utf-8")
            (tpath / "references" / "domains.md").write_text("# Domains", encoding="utf-8")
            (tpath / "references" / "user-env.md").write_text("SECRET_HOST_ENV", encoding="utf-8")

            old = os.environ.get("SUPER_PROMPT_SKILL_DIR")
            os.environ["SUPER_PROMPT_SKILL_DIR"] = str(tpath)
            try:
                rules_txt, loaded = core.load_pure_super_prompt_rules()
            finally:
                if old is None:
                    os.environ.pop("SUPER_PROMPT_SKILL_DIR", None)
                else:
                    os.environ["SUPER_PROMPT_SKILL_DIR"] = old

            self.assertIn("SKILL.md", loaded)
            self.assertIn("domains.md", loaded)
            self.assertNotIn("user-env.md", loaded)
            self.assertNotIn("SECRET_HOST_ENV", rules_txt)

    def test_bundled_methodology_loads_by_default(self) -> None:
        rules_txt, loaded = core.load_pure_super_prompt_rules()
        self.assertIn("SKILL.md", loaded)
        self.assertIn("domains.md", loaded)
        self.assertIn("universal.md", loaded)
        self.assertGreater(len(rules_txt), 1000)

    def test_atomic_archive_save_and_mcp_rpc_dispatch(self) -> None:
        init_res = server.dispatch({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init_res["serverInfo"]["name"], "super-prompt-iso")

        tools_res = server.dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in tools_res["tools"]]
        self.assertEqual(
            tool_names,
            ["generate_super_prompt", "save_super_prompt", "isolation_status", "lint_super_prompt"],
        )

        status_res = server.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "isolation_status", "arguments": {}},
            }
        )
        parsed_status = json.loads(status_res["content"][0]["text"])
        self.assertTrue(parsed_status["rules_ok"])
        self.assertTrue(parsed_status["user_env_excluded"])

        with tempfile.TemporaryDirectory() as tmp:
            save_res = server.dispatch(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "save_super_prompt",
                        "arguments": {
                            "work_dir": tmp,
                            "title": "Sample Audit Spec",
                            "prompt_text": "# Specification\nRun tests.",
                            "engine_used": "test",
                        },
                    },
                }
            )
            payload = json.loads(save_res["content"][0]["text"])
            self.assertTrue(payload["ok"])
            saved_file = Path(payload["saved_path"])
            self.assertTrue(saved_file.is_file())
            self.assertIn("ARCHIVE ONLY", saved_file.read_text(encoding="utf-8"))

    def test_prompt_lint_and_blind_eval_harness(self) -> None:
        good_spec = (
            "# Demo Specification\n\n"
            "## 0. Fact Scope & Assumptions\n"
            "- [Assumption] Cross-platform CLI.\n\n"
            "## 1. Quality Anchor\n"
            "Production-grade tool.\n\n"
            "## 2. Anti-Patterns\n"
            "Must not hardcode paths.\n\n"
            "## 3. Verification Loop\n"
            "Run unittest and confirm exit 0.\n"
        )
        lint_ok = server.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "lint_super_prompt", "arguments": {"prompt_text": good_spec}},
            }
        )
        parsed_ok = json.loads(lint_ok["content"][0]["text"])
        self.assertTrue(parsed_ok["ok"])
        self.assertEqual(parsed_ok["error_count"], 0)

        lint_bad = server.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "lint_super_prompt",
                    "arguments": {"prompt_text": "# Short\n바로 실행할까요?\n"},
                },
            }
        )
        parsed_bad = json.loads(lint_bad["content"][0]["text"])
        self.assertFalse(parsed_bad["ok"])
        self.assertGreaterEqual(parsed_bad["error_count"], 2)

        sys.path.insert(0, str(PKG_DIR / "eval"))
        import harness

        # Verify position-bias reconciliation logic explicitly
        self.assertEqual(harness.reconcile_dual_order(True, "X", "Y"), "treatment")
        self.assertEqual(harness.reconcile_dual_order(True, "X", "X"), "position_bias_undecided")
        self.assertEqual(harness.reconcile_dual_order(False, "undecided", "undecided"), "undecided")

        eval_rep = harness.run_evaluation(backend="mock", include_holdout=True, seed=42)
        self.assertEqual(eval_rep["summary"]["total_tasks"], 15)
        self.assertEqual(eval_rep["summary"]["lint_passed"], 15)
        self.assertEqual(eval_rep["summary"]["position_bias_undecided"], 0)


if __name__ == "__main__":
    unittest.main()
