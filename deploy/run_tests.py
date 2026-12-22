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
tests = list(walk(DiscoverRunner(verbosity=0).build_suite(["crm"])))
# تست‌هایی که برای هر مورد یک تعمیرگاه کامل می‌سازند (create_tenant) چند برابر کندترند
slow = {f"{type(t).__module__}.{type(t).__qualname__}" for t in tests
        if any(c.__name__ in ("PlatformBase", "TenancyTests") for c in type(t).__mro__)}
for name, n in Counter(f"{type(t).__module__}.{type(t).__qualname__}" for t in tests).items():
    print("CLASS", name, n, n * (6 if name in slow else 1))
"""


def main():
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings")}
    out = subprocess.run([sys.executable, "-c", DISCOVER], cwd=ROOT, env=env, capture_output=True, text=True)
    found = re.findall(r"^CLASS (\S+) (\d+) (\d+)$", out.stdout, re.M)
    total = sum(int(n) for _name, n, _cost in found)
    classes = Counter({name: int(cost) for name, _n, cost in found})
    if not total:
        print(out.stderr)
        return 1
    jobs = max(1, min(4, os.cpu_count() or 1))
    groups = [[0, []] for _ in range(jobs)]
    for name, cost in classes.most_common():
        g = min(groups, key=lambda x: x[0])
        g[0] += cost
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
