"""همه تست‌های crm را در چند پردازه هم‌زمان اجرا می‌کند (برای deploy/verify.sh؛ روی سرور لازم نیست).

هیچ تستی حذف نمی‌شود: تعداد اجراشده باید دقیقاً با تعداد کشف‌شده یکی باشد، وگرنه نتیجه «رد» است.
"""
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DISCOVER = """
import django, unittest
from collections import Counter
django.setup()
from django.test.runner import DiscoverRunner
def walk(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): yield from walk(t)
        else: yield t
for name, n in Counter(f"{type(t).__module__}.{type(t).__qualname__}" for t in walk(DiscoverRunner(verbosity=0).build_suite(["crm"]))).items():
    print("CLASS", name, n)
"""


def main():
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings")}
    out = subprocess.run([sys.executable, "-c", DISCOVER], cwd=ROOT, env=env, capture_output=True, text=True)
    classes = Counter({m[1]: int(m[2]) for m in re.finditer(r"^CLASS (\S+) (\d+)$", out.stdout, re.M)})
    total = sum(classes.values())
    if not total:
        print(out.stderr)
        return 1
    jobs = max(1, min(4, os.cpu_count() or 1))
    groups = [[0, []] for _ in range(jobs)]
    for name, n in classes.most_common():
        g = min(groups, key=lambda x: x[0])
        g[0] += n
        g[1].append(name)
    ran, ok = 0, True
    with tempfile.TemporaryDirectory() as tmp:
        # هر دسته کش فایلی خودش را دارد؛ کش مشترک، شمارنده «قفل ورود» دسته‌ها را قاطی می‌کند
        procs = []
        for i, (_n, names) in enumerate(g for g in groups if g[1]):
            Path(tmp, f"test_settings_{i}.py").write_text(
                f"from config.settings import *\nCACHES['default']['LOCATION'] = {str(Path(tmp, f'cache{i}'))!r}\n")
            procs.append(subprocess.Popen(
                [sys.executable, "manage.py", "test", *names, f"--settings=test_settings_{i}", f"--pythonpath={tmp}"],
                cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
        pool = ThreadPoolExecutor(len(procs))
        for proc, (text, _err) in zip(procs, pool.map(lambda p: p.communicate(), procs)):
            m = re.search(r"^Ran (\d+) tests?", text, re.M)
            ran += int(m[1]) if m else 0
            if proc.returncode or not m:
                ok = False
                print(text)
    if ran != total:
        ok = False
        print(f"ERROR: از {total} تست فقط {ran} تا اجرا شد")
    print(f"Ran {ran} tests in {len(procs)} parallel groups")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
