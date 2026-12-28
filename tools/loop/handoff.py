"""Parse bounded worker handoffs without executing generated shell text."""
import re
import sys
from pathlib import Path


def parse(text, issue):
    first, _, brief = text.partition('\n')
    match = re.fullmatch(r'(CI_WAIT|DESIGN|REVIEW|ROUTINE) ([1-9][0-9]*) ([0-9a-f]{40})', first.strip())
    if not match or match[2] != str(issue):
        return None
    kind = match[1]
    if kind != 'CI_WAIT' and not (0 < len(brief.strip()) <= 5000):
        return None
    return kind, match[3]


if __name__ == '__main__':
    found = parse(Path(sys.argv[1]).read_text(), sys.argv[2])
    if found:
        print(*found)
