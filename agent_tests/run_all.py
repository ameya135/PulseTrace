"""Run all PulseTrace LangGraph agent test workflows sequentially."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

_repo_root = Path(__file__).resolve().parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

from agent_tests import (  # noqa: E402
    hierarchical_content_team,
    supervisor_research_math,
    swarm_customer_support,
)


def main() -> None:
    modules = [
        ("supervisor_research_math", supervisor_research_math),
        ("swarm_customer_support", swarm_customer_support),
        ("hierarchical_content_team", hierarchical_content_team),
    ]
    print("PulseTrace agent_tests — running workflows (requires OPENAI_API_KEY).\n")
    for name, mod in modules:
        print(f"--- {name} ---")
        try:
            out = mod.run()
            print("  trace_id:  ", out.get("trace_id"))
            print("  session_id:", out.get("session_id"))
            if "thread_id" in out:
                print("  thread_id: ", out.get("thread_id"))
            print("  ok")
        except Exception:  # noqa: BLE001 — demo runner surfaces failures per workflow
            print("  FAILED")
            traceback.print_exc()
        print()
    print("Done. Open the PulseTrace dashboard and search by trace_id if the collector is up.")


if __name__ == "__main__":
    main()
