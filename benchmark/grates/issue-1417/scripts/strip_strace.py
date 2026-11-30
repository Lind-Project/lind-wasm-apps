"""Remove strace-grate trace records from a captured stderr stream, keeping the program's own text."""
import re
import sys

t = sys.stdin.read()
names = sorted(set(re.findall(r"(?m)^([a-z_][a-z_0-9]*)\(", t)), key=len, reverse=True)
if names:
    t = re.sub(r"(?:%s)\([^\n]*?\) = -?[0-9]+\n" % "|".join(map(re.escape, names)), "", t)
sys.stdout.write(t)
