# Create a file and run: python .\tools\find_unused_backend_files.py
import os, re, sys

ROOT = os.path.abspath("backend")
if not os.path.isdir(ROOT):
    print("Run this from repository root where 'backend' exists."); sys.exit(1)

py_files = []
for dirpath, _, filenames in os.walk(ROOT):
    for f in filenames:
        if f.endswith(".py"):
            py_files.append(os.path.join(dirpath, f))

# Read all source text
all_text = ""
for p in py_files:
    try:
        all_text += open(p, "r", encoding="utf-8").read() + "\n"
    except:
        pass

candidates = []
for p in py_files:
    basename = os.path.splitext(os.path.basename(p))[0]
    rel = os.path.relpath(p, ROOT).replace(os.sep, ".")
    module_dot = "backend." + rel[:-3] if rel.endswith(".py") else "backend." + rel
    # ignore common entrypoints
    if basename in ("__init__", "main", "main_demo"):
        continue
    # heuristics: look for explicit imports or dotted module usage or filename usage
    patterns = [
        rf"\bimport\s+{re.escape(basename)}\b",
        rf"\bfrom\s+{re.escape(basename)}\b",
        re.escape(module_dot),
        rf"\b{re.escape(basename)}\."
    ]
    found = any(re.search(pat, all_text) for pat in patterns)
    if not found:
        candidates.append((p, basename, module_dot))

if not candidates:
    print("No obvious unused files detected by this heuristic.")
else:
    print("Potentially unused files (heuristic):")
    for p, b, m in candidates:
        print(f"- {p}  (basename='{b}', module='{m}')")

print("\nNotes: this is a heuristic. It can produce false positives (dynamic imports, CLI usage, referenced only in templates, tested only, used by name strings, etc.). Review before deleting.")