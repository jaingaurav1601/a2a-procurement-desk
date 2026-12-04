"""Bundle the Python package and the sample project into docs/bundle.js for the browser demo (Pyodide)."""
import json
import os

root = os.path.dirname(os.path.abspath(__file__))
files = {}
pkg = os.path.join(root, "procurement_agents")
for f in sorted(os.listdir(pkg)):
    if f.endswith(".py") and f != "mcp_server.py":
        files[f] = open(os.path.join(pkg, f), encoding="utf-8").read()
sample = {}
for dp, _, fs in os.walk(os.path.join(root, "data")):
    for f in sorted(fs):
        if f.endswith((".txt", ".csv")):
            p = os.path.join(dp, f)
            sample[os.path.relpath(p, os.path.join(root, "data"))] = open(p, encoding="utf-8").read()
os.makedirs(os.path.join(root, "docs"), exist_ok=True)
with open(os.path.join(root, "docs", "bundle.js"), "w", encoding="utf-8") as out:
    out.write("window.BUNDLE=" + json.dumps({"py": files, "sample": sample}) + ";\n")
print(len(files), "py files,", len(sample), "sample files")
