"""CI check: python -m scripts.validate_approved_repairs"""
from __future__ import annotations
from healer.approved import validate_directory


def main() -> int:
    n = validate_directory()
    print(f'Approved repair documents validated: {n}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
