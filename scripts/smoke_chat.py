"""Live smoke test: ask the spec's five questions against a running API.

Needs `make api` and a model key in .env. Usage: python scripts/smoke_chat.py [API_URL]
"""

import json
import sys

import httpx

API = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
QUESTIONS = [
    "Show me ADUs issued in 2025",
    "How long do detached ADUs take in RS zones vs RM zones?",
    "What zone is 3580 Stetson Ave in and how fast do permits get issued there?",
    "Which areas had the most stalled ADU projects?",
    "Why will my ADU get denied?",
]


def main() -> None:
    for q in QUESTIONS:
        d = httpx.post(f"{API}/chat", json={"message": q}, timeout=90).json()
        spec = {k: v for k, v in (d["filter_spec"] or {}).items() if v not in (None, [], False)}
        print("Q:", q)
        print("  spec:", json.dumps(spec))
        if d.get("zone"):
            print("  zone:", d["zone"])
        if d["stats"]:
            p = d["stats"]["projects"]
            print(f"  totals: {p['n']} projects, median {p['median_days_to_issue']} days")
        if d.get("groups"):
            top = [(g["group"], g["n"], g["median_days_to_issue"], g["n_stalled"]) for g in d["groups"]["groups"][:5]]
            print("  groups (group, projects, median, stalled):", top)
        print("  A:", d["answer"])
        print(f"  model: {d['model_used']} fallback: {d['fallback_used']} {d['latency_ms']} ms\n")


if __name__ == "__main__":
    main()
