"""Schedule clock-only Codex reset notices in the worker's local timezone."""
import datetime as dt
import re
import sys

def delay(message, now):
    match = re.search(r'try again at (\d{1,2}:\d{2} [AP]M)\b', message, re.I)
    if not match:
        return 1800
    try:
        clock = dt.datetime.strptime(match[1], '%I:%M %p').time()
    except ValueError:
        return 1800
    reset = dt.datetime.combine(now.date(), clock)
    if reset < now - dt.timedelta(minutes=1):
        reset += dt.timedelta(days=1)
    return max(90, int(reset.timestamp() - now.timestamp()) + 90)

if __name__ == '__main__':
    print(delay(sys.stdin.read(), dt.datetime.now()))
