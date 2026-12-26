"""Start file of the runtime package: Python, libraries and Tesseract, without the program's own code.

    "iTEC AutoKey Runtime.exe" <app folder> [options for app/main.py]
"""
import runpy
import sys

if __name__ == "__main__":
    folder = sys.argv.pop(1)
    sys.dont_write_bytecode = False  # packaged programs turn this cache off, which would slow every start
    sys.path.insert(0, folder)
    runpy.run_path(folder + r"\main.py", run_name="__main__")
