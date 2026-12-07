#!/usr/bin/env python3
"""Validate Rose-survey v1 documents or convert the schema 1 continental survey."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import survey


def main():
    parser = argparse.ArgumentParser(description='Rose survey format tool')
    commands = parser.add_subparsers(dest='command', required=True)
    validate = commands.add_parser('validate', help='Validate a Rose-survey v1 document.')
    validate.add_argument('file')
    convert = commands.add_parser('convert', help='Convert a schema 1 continental survey to Rose-survey v1.')
    convert.add_argument('file')
    convert.add_argument('--output', default='Rose-survey.json')
    args = parser.parse_args()
    try:
        raw = survey.load(args.file)
        document = survey.validate(raw) if args.command == 'validate' else survey.from_legacy(raw)
        if args.command == 'convert':
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8')
        kinds = {}
        for feature in document['features']:
            kinds[feature['kind']] = kinds.get(feature['kind'], 0) + 1
        summary = ', '.join(f'{count} {kind}' for kind, count in sorted(kinds.items()))
        links = sum(1 for feature in document['features'] if feature.get('approach_landmark'))
        print(f"Rose-survey v1: {document['title']} - {len(document['features'])} features ({summary}); "
              f'{links} approach links.')
        if args.command == 'convert':
            print(f'Wrote {args.output}. No route, destination or world save was changed.')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
