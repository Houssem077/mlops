import json
import unittest
from pathlib import Path
import pandas as pd
from app.feature_engineering import ALL_FEATURES, prepare_features

ROOT=Path(__file__).resolve().parent.parent

class FeatureEngineeringTests(unittest.TestCase):
    def test_contract(self):
        c=json.loads((ROOT/"models_v5/feature_contract.json").read_text())
        self.assertEqual(ALL_FEATURES,c["input_features_after_engineering"])
        self.assertEqual(len(ALL_FEATURES),32)
    def test_error_code_numeric(self):
        c=json.loads((ROOT/"models_v5/feature_contract.json").read_text())
        s=json.loads((ROOT/"models_v5/inference_reference_examples.json").read_text())[0]["features_after_engineering"]
        raw={k:s[k] for k in c["raw_features_expected"]}
        raw["error_code"]="500.0"
        result=prepare_features(pd.DataFrame([raw]))
        self.assertEqual(result["error_code"].iloc[0],"500")
    def test_error_code_text(self):
        c=json.loads((ROOT/"models_v5/feature_contract.json").read_text())
        s=json.loads((ROOT/"models_v5/inference_reference_examples.json").read_text())[0]["features_after_engineering"]
        raw={k:s[k] for k in c["raw_features_expected"]}
        raw["error_code"]="db_timeout"
        result=prepare_features(pd.DataFrame([raw]))
        self.assertEqual(result["error_code"].iloc[0],"DB_TIMEOUT")
    def test_missing_feature_rejected(self):
        with self.assertRaises(ValueError):prepare_features(pd.DataFrame([{"source":"Server"}]))

if __name__=='__main__':unittest.main()
