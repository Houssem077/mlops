"""Read-only smoke test for Extra Trees v5; does not touch DB/Executor/Ollama."""
import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd
from app.feature_engineering import ALL_FEATURES, prepare_features

root = Path(__file__).resolve().parent.parent
models = root / "models_v5"
metadata = json.loads((models / "model_metadata_extratrees.json").read_text())
contract = json.loads((models / "feature_contract.json").read_text())
examples = json.loads((models / "inference_reference_examples.json").read_text())
assert ALL_FEATURES == contract["input_features_after_engineering"]
model = joblib.load(models / "incident_pipeline_extratrees.joblib")
assert list(map(str, model.classes_)) == metadata["classes"]
assert len(examples) > 0

for idx, example in enumerate(examples, 1):
    expected_features = example["features_after_engineering"]
    raw = {k: expected_features[k] for k in contract["raw_features_expected"]}
    x = prepare_features(pd.DataFrame([raw]))
    for feat in ALL_FEATURES:
        expected, actual = expected_features[feat], x.iloc[0][feat]
        if isinstance(expected, (int,float)):
            assert np.isclose(float(actual), float(expected), rtol=1e-6, atol=1e-6), (idx,feat,actual,expected)
        else:
            assert str(actual) == str(expected), (idx,feat,actual,expected)
    prediction = str(model.predict(x)[0])
    assert prediction == example["expected_action"], (idx,prediction,example["expected_action"])
    probabilities = model.predict_proba(x)[0]
    for label, probability in zip(model.classes_, probabilities):
        expected = example["expected_probabilities"][str(label)]
        assert np.isclose(float(probability), float(expected), atol=1e-6, rtol=1e-6), (idx,label,probability,expected)
    print(f"PASS {idx}/{len(examples)}: {prediction}")
print("SUCCESS: all reference examples, feature engineering and probabilities match.")
