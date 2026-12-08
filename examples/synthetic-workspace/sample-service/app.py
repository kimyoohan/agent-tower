#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic sample service for Agent Tower and codesym demonstrations."""
from __future__ import annotations

import json
import sys


class LedgerAccount:
    def __init__(self, code: str, balance_cents: int = 0) -> None:
        self.code = code
        self.balance_cents = balance_cents

    def apply_delta(self, delta_cents: int) -> int:
        self.balance_cents += delta_cents
        return self.balance_cents


def summarize_accounts(accounts: list[LedgerAccount]) -> dict[str, int]:
    total = sum(acc.apply_delta(0) for acc in accounts)
    return {"count": len(accounts), "total_cents": total}


if __name__ == "__main__":
    sample = [LedgerAccount("CASH", 12500), LedgerAccount("REV", 8500)]
    if "--self-check" in sys.argv:
        print(json.dumps({"ok": True, **summarize_accounts(sample)}))
    else:
        print(summarize_accounts(sample))
