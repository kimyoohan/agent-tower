# -*- coding: utf-8 -*-
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_DIR))

import catalog
import mcp_server
import programs
import tower


class TowerCoreTests(unittest.TestCase):
    def test_init_verify_build_find_handoff_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = os.environ.get("AGENT_TOWER_DATA_DIR")
            os.environ["AGENT_TOWER_DATA_DIR"] = tmp
            try:
                programs.invalidate()
                init_res = tower.init_workspace(tmp)
                self.assertTrue(init_res["ok"])
                self.assertTrue((Path(tmp) / "tower.config.json").is_file())
                self.assertTrue(tower.local_only_enabled())

                ver_res = programs.verify_all(check_urls=False)
                self.assertIn("tower-self", ver_res)
                self.assertEqual(ver_res["tower-self"]["broken"], 0)

                tower.build()
                self.assertTrue((Path(tmp) / "dashboard.html").is_file())
                self.assertTrue((Path(tmp) / "CATALOG.md").is_file())
                self.assertTrue((Path(tmp) / "catalog.json").is_file())

                hits = catalog.search("tower")
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["id"], "tower-self")

                ho = catalog.find_handoff(query="tower")
                self.assertGreaterEqual(len(ho["handoff_files"]), 1)

                # MCP JSON-RPC dispatch checks
                rpc_init = mcp_server.dispatch({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
                self.assertEqual(rpc_init["serverInfo"]["name"], "tower")

                rpc_find = mcp_server.dispatch(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "tower_find", "arguments": {"query": "tower"}},
                    }
                )
                parsed_find = json.loads(rpc_find["content"][0]["text"])
                self.assertEqual(parsed_find["total"], 1)

                # Two-stage isolated pipeline test (Stage 1 lint gate + archive + Stage 2 codesym)
                import pipeline

                bad_pipe = pipeline.run_two_stage_pipeline(
                    request="Add unit test",
                    work_dir=tmp,
                    title="bad-pipe",
                    mock_spec_text="# Too short\n바로 실행할까요?\n",
                )
                self.assertFalse(bad_pipe["ok"])
                self.assertEqual(bad_pipe["stage_failed"], "stage_1_lint")

                good_spec = (
                    "# Pipeline Spec\n\n"
                    "## 0. Fact Scope & Assumptions\n"
                    "- [Assumption] Local repo.\n\n"
                    "## 1. Quality Anchor\n"
                    "Zero regressions.\n\n"
                    "## 2. Anti-Patterns\n"
                    "Must not leak paths.\n\n"
                    "## 3. Verification Loop\n"
                    "Run unittest.\n"
                )
                ok_pipe = pipeline.run_two_stage_pipeline(
                    request="Add unit test",
                    work_dir=tmp,
                    title="good-pipe",
                    mock_spec_text=good_spec,
                )
                self.assertTrue(ok_pipe["ok"])
                self.assertTrue(ok_pipe["isolated_stage1"])
                self.assertTrue(ok_pipe["codesym_supplied_in_stage2_only"])
                self.assertTrue(Path(ok_pipe["archive_path"]).is_file())
            finally:
                if old_dir is None:
                    os.environ.pop("AGENT_TOWER_DATA_DIR", None)
                else:
                    os.environ["AGENT_TOWER_DATA_DIR"] = old_dir


if __name__ == "__main__":
    unittest.main()
