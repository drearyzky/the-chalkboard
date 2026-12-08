"""Re-run an fmsave export and print the full error, with folder names removed, for a bug report.

Usage: python fmsave_trace.py SAVE.fm TABLE
"""
import os
import re
import sys
import traceback

import fmsave
import fmsave.cli as cli

save, table = sys.argv[1], sys.argv[2]
cli._run_guarded = lambda a: (cli._run_command(a), None)   # let the real error through
try:
    cli.main(["export", save, table, "--all", "--format", "json", "-o", os.devnull])
    print("No error this time.")
except Exception:
    text = traceback.format_exc()
    text = re.sub(r'File "[^"]*[\\/]((?:fmsave[\\/])?[^"\\/]+)"', r'File "\1"', text)   # keep file names, drop folders
    print(f"fmsave {fmsave.__version__}, table {table}\n{text}")
