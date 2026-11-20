import argparse
from tasks import list_tasks

RECORDS = [{"status": "todo"}, {"status": "deleted"}]

def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-deleted", action="store_true")
    parser.parse_args(argv)
    print(list_tasks(RECORDS))
