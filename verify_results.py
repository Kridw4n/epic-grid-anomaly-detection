"""Recompute held-out row metrics using the same detector path as the replay."""
from sklearn.metrics import confusion_matrix, average_precision_score, roc_auc_score, precision_score, recall_score, f1_score
from app import TEST_RUNS, score_run

rows = []
for name in TEST_RUNS:
    events = score_run(name)
    rows.extend(events)
    print(f'{name:8} rows={len(events):4} alert_rows={sum(x["alert"] for x in events):4}')
y = [int(r['label'] != 'normal') for r in rows]
pred = [int(r['alert']) for r in rows]
score = [r['score'] for r in rows]
tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
print(f'\nTN={tn}, FP={fp}, FN={fn}, TP={tp}')
print(f'Recall={recall_score(y,pred):.6f}  FPR={fp/(tn+fp):.6f}  Precision={precision_score(y,pred):.6f}  F1={f1_score(y,pred):.6f}')
print(f'Average precision={average_precision_score(y,score):.6f}  ROC AUC={roc_auc_score(y,score):.6f}')
print('Matches notebook confusion matrix:', (tn, fp, fn, tp) == (4341, 34, 12, 2729))
if (tn, fp, fn, tp) != (4341, 34, 12, 2729):
    raise SystemExit('Mismatch: inspect environment versions and dataset.')
