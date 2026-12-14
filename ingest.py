"""Build the persistent index. Querying is a separate program (ask.py)."""
import argparse
from pathlib import Path
from titancloud.config import PDF_PATH
from titancloud.ingestion import build_index

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf', type=Path, default=PDF_PATH)
    parser.add_argument('--rebuild', action='store_true')
    args = parser.parse_args()
    build_index(args.pdf.resolve(), rebuild=args.rebuild)

if __name__ == '__main__':
    main()
