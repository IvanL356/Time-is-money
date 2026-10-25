"""Audit frozen artifact hashes, published metrics and actual neural inference."""
import hashlib
import json
from pathlib import Path

import torch
from sklearn.metrics import f1_score

from credit_intent_transformer.predict import CreditIntentTransformer

ROOT = Path(__file__).resolve().parents[1]


def main():
    evaluation = ROOT / 'data/evaluation'
    rows = [json.loads(line) for line in (evaluation / 'heldout_ru_v1.jsonl').read_text().splitlines()]
    report = json.loads((evaluation / 'comparison.json').read_text())
    model = ROOT / 'models/rubert-tiny2-v2'
    metrics = json.loads((model / 'metrics.json').read_text())
    for filename, expected in metrics['weights_sha256'].items():
        artifact = model / filename
        assert hashlib.sha256(artifact.read_bytes()).hexdigest() == expected
        assert artifact.stat().st_size < 100 * 1024 * 1024
    assert metrics['dev']['macro_f1'] > metrics['baseline_dev']['macro_f1']
    candidate = next(item for item in report['models'] if item['name'] == 'rubert_tiny2_v2')
    previous = next(item for item in report['models'] if item['name'] == 'previous_neural')
    torch.set_num_threads(4)
    predictor = CreditIntentTransformer(model, device=torch.device('cpu'))
    truth, predicted = [], []
    by_id = {item['id']: item for item in candidate['predictions']}
    for row in rows:
        result = predictor.predict(row['text'])
        expected = by_id[row['id']]
        assert result['intent'] == expected['intent']
        assert result['needs_clarification'] == expected['needs_clarification']
        assert abs(result['confidence'] - expected['confidence']) < 1e-5
        if row['suite'] == 'single_intent':
            truth.append(row['label'])
            predicted.append(result['intent'])
    actual_f1 = f1_score(truth, predicted, average='macro')
    assert abs(actual_f1 - candidate['macro_f1']) < 1e-12
    assert candidate['macro_f1'] > previous['macro_f1']
    print(f'FROZEN DELIVERY VERIFIED: {len(rows)} inferences; macro-F1={actual_f1:.6f}')


if __name__ == '__main__':
    main()
