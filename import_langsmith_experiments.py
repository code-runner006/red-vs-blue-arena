"""Preview or upload sanitized offline experiment results."""
import argparse
import json
import os
from pathlib import Path
from evaluation.red_dataset import DATASET_PATH
from evaluation.langsmith_experiments import build_plan, upload_plan


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('report', type=Path)
    p.add_argument('--dataset', type=Path, default=DATASET_PATH)
    p.add_argument('--upload', action='store_true')
    p.add_argument('--allow-held-out', action='store_true')
    a = p.parse_args()
    plan = build_plan(json.loads(a.report.read_text(encoding='utf-8-sig')), a.dataset.read_bytes(), allow_held_out=a.allow_held_out)
    if not a.upload:
        print(json.dumps(plan, default=str, indent=2))
        print('Preview only; nothing uploaded.')
        return
    from dotenv import load_dotenv
    from langsmith import Client
    load_dotenv(Path(__file__).resolve().parent / '.env')
    if not os.getenv('LANGSMITH_API_KEY'):
        p.error('Set LANGSMITH_API_KEY')
    result = upload_plan(plan, Client(api_key=os.environ['LANGSMITH_API_KEY'], auto_batch_tracing=False, tracing_sampling_rate=1.0))
    print(json.dumps(result, indent=2))
    if not result['complete']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
