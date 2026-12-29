"""Read repository records by index, milestone ID, record ID or text."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("action", choices=("index", "milestone", "get", "search"))
parser.add_argument("value", nargs="?", default="")
args = parser.parse_args()
address = (Path(__file__).parent / ".enki-records").read_text().strip()
with urlopen(
    address + "/" + args.action + "?" + urlencode({"q": args.value}), timeout=8
) as response:
    print(json.dumps(json.load(response), ensure_ascii=False, indent=2))
