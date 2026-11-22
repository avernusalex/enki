"""Check coverage and summarize one completed external Reviewer comparison."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import statistics

from enki.run_report import report_estimates, report_tokens


DATASETS = ('cross', 'qodo', 'swe', 'github')
ARMS = ('original', 'current-high', 'current-medium')


def lines(path):
    with path.open() as file:
        return [json.loads(line) for line in file if line.strip()]


def summarize_rows(run_root):
    rows = []
    for dataset in DATASETS:
        measured = lines(run_root / f'run-{dataset}' / 'comparison.jsonl')
        graded = lines(run_root / 'grades' / f'{dataset}.jsonl')
        key = lambda item: (item['case'], item['variant'])
        by_key = {key(item): item for item in graded}
        if len(measured) != 30 or len(graded) != 30 or len(by_key) != 30:
            raise ValueError(f'{dataset} must have 30 measured and graded rows')
        if {key(item) for item in measured} != set(by_key):
            raise ValueError(f'{dataset} measured and graded rows differ')
        for item in measured:
            if 'error' in item:
                raise ValueError(f'Failed invocation: {item["case"]} {item["variant"]}')
            outcome = by_key[key(item)]
            usage = item['usage']
            tokens = report_tokens(usage, {'state': 'measured'})
            costs = report_estimates(tokens, item['model'], 'codex')
            estimated = costs['api_standard_short_usd']['value']
            if estimated is None:
                raise ValueError(f'No estimate for {item["model"]}')
            rows.append({
                'dataset': dataset, 'case': item['case'], 'variant': item['variant'],
                'order': item['order'], 'model': item['model'], 'effort': item['effort'],
                'seconds': item['seconds'], 'attempts': item.get('attempts', 1),
                'timed_out_seconds': item.get('timed_out_seconds', 0),
                'prompt_bytes': item['prompt_bytes'],
                'shell_calls': len(item['tool_commands']),
                'input_tokens': usage['input_tokens'],
                'cached_input_tokens': usage['cached_input_tokens'],
                'uncached_input_tokens': tokens['input_no_cache'],
                'output_tokens': usage['output_tokens'],
                'reasoning_output_tokens': usage['reasoning_output_tokens'],
                'cache_write_input_tokens': usage.get('cache_write_input_tokens', 0),
                'api_standard_usd': round(estimated, 8),
                'verdict': outcome['verdict'],
                'gold_found': len(outcome['hits']), 'gold_total': outcome['total_gold'],
                'matched_gold_indices': ' '.join(str(h['gold_index']) for h in outcome['hits']),
            })
    return sorted(rows, key=lambda row: (row['dataset'], row['case'], row['variant']))


def print_summary(rows):
    print('| Dataset | Reviewer | Cases | Gold matched | Total time | Median | API estimate |')
    print('|---|---|---:|---:|---:|---:|---:|')
    for dataset in (*DATASETS, 'all'):
        for arm in ARMS:
            batch = [row for row in rows if row['variant'] == arm
                     and (dataset == 'all' or row['dataset'] == dataset)]
            target_count = sum(row['gold_total'] for row in batch)
            hits = sum(row['gold_found'] for row in batch)
            seconds = sum(row['seconds'] for row in batch)
            median = statistics.median(row['seconds'] for row in batch)
            usd = sum(row['api_standard_usd'] for row in batch)
            print(f'| {dataset} | {arm} | {len(batch)} | {hits}/{target_count} | '
                  f'{seconds:.2f} s | {median:.2f} s | ${usd:.4f} |')
    print()
    for arm in ARMS:
        clean = [row['verdict'] for row in rows if row['dataset']=='cross'
                 and row['variant']==arm and row['gold_total']==0]
        whole = [row for row in rows if row['variant']==arm]
        print(f'{arm}: clean controls {dict(Counter(clean))}, '
              f'uncached input {sum(row["uncached_input_tokens"] for row in whole)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_root', type=Path)
    parser.add_argument('--csv', type=Path)
    args = parser.parse_args()
    rows = summarize_rows(args.run_root)
    print_summary(rows)
    if args.csv:
        with args.csv.open('w', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)


if __name__ == '__main__':
    main()
