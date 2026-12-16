#!/usr/bin/env python3
"""Print a review config, optionally adding performance to the default lineup."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performance", action="store_true", help="include Percy")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / ".cache/peanut-review/.peanut-review.json").read_text())
    if args.performance and not any(agent["name"] == "Percy" for agent in config["agents"]):
        curator = next(agent for agent in config["agents"] if agent.get("role") == "curator")
        performance = {
            key: curator[key]
            for key in ("model", "reasoningEffort", "runner")
            if key in curator
        }
        performance.update(name="Percy", persona="percy.md")
        config["agents"].insert(config["agents"].index(curator), performance)
    print(json.dumps(config, indent=2))


if __name__ == "__main__":
    main()
