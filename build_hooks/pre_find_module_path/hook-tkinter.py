"""Keep tkinter discoverable when PyInstaller's sandboxed Tcl probe fails."""


def pre_find_module_path(_hook_api):
    # Tcl/Tk data and binaries are explicitly supplied by build_release.bat.
    return
