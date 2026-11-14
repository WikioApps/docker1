import os
import sys
from urllib.request import urlopen

try:
    with urlopen(f"http://127.0.0.1:{int(os.environ.get('PORT', '8080'))}/", timeout=3) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
