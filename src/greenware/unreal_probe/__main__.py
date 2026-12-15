"""Install the native editor probe from a Greenware wheel."""
import argparse
from pathlib import Path

from . import install


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="existing .uproject")
    parser.add_argument("--editor", required=True, type=Path, help="UnrealEditor-Cmd executable")
    parser.add_argument("--built", type=Path, help="alternate RunUAT BuildPlugin output for this editor")
    args = parser.parse_args()
    try:
        print(install(args.project, args.editor, args.built))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
