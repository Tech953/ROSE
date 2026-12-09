#!/usr/bin/env python3
"""Write or check the pinned Rose engine-fidelity baseline."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fidelity

FIXTURE = ROOT / 'tests' / 'fidelity-baseline.json'


def main():
    parser = argparse.ArgumentParser(description='Rose engine-fidelity baseline')
    parser.add_argument('--write', action='store_true', help='replace the pinned baseline')
    parser.add_argument('--output', default=str(FIXTURE), help='baseline file to read or write')
    args = parser.parse_args()
    path = Path(args.output)
    current = fidelity.baseline()
    if args.write:
        path.write_text(json.dumps(current, indent=2) + '\n', encoding='utf-8')
        print(f'Wrote {path}. Review the section diff and commit it with the intended change.')
        return
    pinned = json.loads(path.read_text(encoding='utf-8'))
    problems = fidelity.compare(current, pinned)
    if problems:
        parser.error('The starting field moved from the pinned baseline:\n' + '\n'.join(problems[:8]))
    print(f'Fidelity baseline matches {len(current["sections"])} sections; '
          f'sha256 {current["sha256"][:12]}.')


if __name__ == '__main__':
    main()
