"""Verify an exact Linux mount point rather than a possibly ephemeral directory."""
import re
from pathlib import Path

def is_persistent_mount(root):
    target = str(Path(root).resolve())
    try:
        with open('/proc/self/mountinfo', encoding='utf-8') as source:
            for line in source:
                fields = line.split()
                if len(fields) > 4:
                    mount = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), fields[4])
                    if mount == target:
                        return True
    except OSError:
        return False
    return False
