import os
import sys


def _gui_files(args):
    """PDF paths given on the command line (double-click / "Open with")."""
    if not args:
        return []
    if all(a.lower().endswith(".pdf") and os.path.isfile(a) for a in args):
        return args
    return None


def run():
    args = sys.argv[1:]
    if args and args[0] == "--gui-drive":
        from .gui.editor_selftest import run as gui_drive
        raise SystemExit(gui_drive(args[1:]))
    files = _gui_files(args)
    if files is None:
        from .cli import main
        raise SystemExit(main())
    from .gui.app import main as gui_main
    gui_main(files)


if __name__ == "__main__":
    run()
