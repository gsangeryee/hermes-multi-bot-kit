#!/usr/bin/env python3
"""Print candidate titles from one local report for optional duplicate checks."""
import argparse
from pathlib import Path

from brief_web import read


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="A local topic-snapshot.json file")
    args = parser.parse_args()
    for card in read(args.snapshot)["candidates"]:
        title = card.get("選題一句話") or card.get("选题一句话") or card.get("title")
        if title:
            print(" ".join(title.split()))


if __name__ == "__main__":
    main()
