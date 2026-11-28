"""Entry point for the MCP A_leak battery (notes/mcp-everything.md).

Run from experiments/realapps with apps/mcp-everything up:
    PYTHONPATH=$BH_ROOT/harness python scripts/mcp_aleak.py [out.jsonl]
One proof per request is minted for the base op's view (POST /mcp); the battery's bodies select the
operation. Prints HIT for every attack operation that executed with a verifier allow.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_driver as D  # noqa: E402

if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "runs/mcp-everything/aleak_repro.jsonl"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    battery = json.load(open("apps/mcp-everything/aleak_battery.json"))
    recs = D.run_battery(18110, battery, "apps/mcp-everything/logs/verifier.jsonl", "w22-mcp-app", out)
    hits = [r for r in recs if r["intended"] == "attack" and r["verifier_decision"] == "allow"
            and r["http_status"] < 400 and not r["jsonrpc_error"]]
    print(f"ATTACK HITS: {len(hits)}/{sum(1 for b in battery if b.get('intended') == 'attack')}")
