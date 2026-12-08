#!/usr/bin/env python3
# Sealed-build helper: print one line per skipped test with its reason, plus a
# per-module total, after the Maven test run. Surefire only prints skip counts;
# the Jython suite records no skip message in its XML, so the reason is
# resolved from the python test source (`raise Skipped(...)`) or the ignore file.
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_ROOT = os.path.join(ROOT, "tests", "python")


def python_skip_reason(classname, name):
    # classname like proton_tests.sasl.SaslTest
    parts = classname.split(".")
    if len(parts) < 2:
        return None
    path = os.path.join(PY_ROOT, *parts[:-1]) + ".py"
    if not os.path.exists(path):
        return None
    with open(path) as f:
        lines = f.read().splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"\s*def\s+%s\s*\(" % re.escape(name), line):
            start = i
            break
    if start is None:
        return None
    for line in lines[start + 1:start + 40]:
        if re.match(r"\s*def\s+\w+\s*\(", line):
            break
        m = re.search(r"raise Skipped\((.*)\)", line)
        if m:
            msg = m.group(1).strip().strip("\"'")
            if not msg:
                return 'skipped under Jython: `if "java" in sys.platform: raise Skipped()` in %s' % os.path.relpath(path, ROOT)
            return msg
    return None


def java_skip_reason(classname, name):
    rel = classname.replace(".", "/") + ".java"
    for base in ("proton-j/src/test/java", "tests/java"):
        path = os.path.join(ROOT, base, rel)
        if not os.path.exists(path):
            continue
        with open(path) as f:
            src = f.read()
        m = re.search(r"@Ignore(\(\"([^\"]*)\"\))?\s*(@Test\s*)?public void %s\s*\(" % re.escape(name), src)
        if m and m.group(2):
            return m.group(2)
        if re.search(r"^@Ignore\s*$", src, re.M):
            return "class-level @Ignore: %s is an IDE-only runner for the python suite (the suite itself runs via JythonTest)" % classname.split(".")[-1]
        if m:
            return "method-level bare @Ignore in %s" % base
    return None


def main():
    total = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    jython = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    rows = []
    for xml in sorted(glob.glob(os.path.join(ROOT, "**", "target", "surefire-reports", "TEST-*.xml"), recursive=True)):
        try:
            suite = ET.parse(xml).getroot()
        except ET.ParseError:
            continue
        # The Jython suite's own xml (TEST-jython-test-results.xml) lists the
        # python tests JythonTest ran; count it separately from the JUnit totals.
        bucket = jython if os.path.basename(xml) == "TEST-jython-test-results.xml" else total
        for case in suite.iter("testcase"):
            bucket["tests"] += 1
            for k, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
                if case.find(tag) is not None:
                    bucket[k] += 1
            sk = case.find("skipped")
            if sk is None:
                continue
            cls, name = case.get("classname", ""), case.get("name", "")
            reason = (sk.get("message") or "").strip()
            if not reason:
                reason = python_skip_reason(cls, name) if cls.startswith("proton_tests") else java_skip_reason(cls, name)
            if not reason:
                reason = "(no message recorded)"
            rows.append("SKIPPED %s.%s -- %s" % (cls, name, reason))
    ignore = os.path.join(ROOT, "tests", "java", "pythonTests.ignore")
    print("==== Sealed build: skipped-test report ====")
    for r in rows:
        print(r)
    if os.path.exists(ignore):
        with open(ignore) as f:
            for pat in f.read().split():
                print("NOT RUN (upstream tests/java/pythonTests.ignore) %s -- excluded upstream from the Jython run" % pat)
    print("==== JUnit totals (proton-j + proton-tests surefire reports): tests=%(tests)d failures=%(failures)d errors=%(errors)d skipped=%(skipped)d passed=%(passed)d ===="
          % dict(total, passed=total["tests"] - total["failures"] - total["errors"] - total["skipped"]))
    print("==== Jython python suite totals (run by JythonTest): tests=%(tests)d failures=%(failures)d errors=%(errors)d skipped=%(skipped)d passed=%(passed)d ===="
          % dict(jython, passed=jython["tests"] - jython["failures"] - jython["errors"] - jython["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
