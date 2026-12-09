import time
from typing import List

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.config import AgentConfig
from app.dataset_builder import PreparedDataset
from app.evaluator import ModelEvaluator
from app.feature_engineering import CATEGORICAL_FEATURES, NUMERICAL_FEATURES
from app.schemas import TrainingCandidateResult


class RetrainingTrainer:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.evaluator = ModelEvaluator()

    def train(
        self,
        dataset: PreparedDataset,
        test_size: float,
        random_state: int,
        enable_model_comparison: bool,
    ) -> tuple:
        X_train, X_test, y_train, y_test = train_test_split(
            dataset.X,
            dataset.y_encoded,
            test_size=test_size,
            random_state=random_state,
            stratify=dataset.y_encoded,
        )

        candidate_definitions = self._get_candidate_definitions(
            random_state=random_state,
            enable_model_comparison=enable_model_comparison,
        )

        trained_candidates = []
        candidate_results: List[TrainingCandidateResult] = []

        for model_name, classifier in candidate_definitions:
            pipeline = self._build_pipeline(classifier)

            start_time = time.time()
            pipeline.fit(X_train, y_train)
            training_time = time.time() - start_time

            evaluation = self.evaluator.evaluate(
                pipeline=pipeline,
                X_test=X_test,
                y_test=y_test,
                label_encoder=dataset.label_encoder,
            )

            candidate_results.append(
                TrainingCandidateResult(
                    model_name=model_name,
                    training_time_sec=round(float(training_time), 6),
                    evaluation=evaluation,
                )
            )

            trained_candidates.append(
                {
                    "model_name": model_name,
                    "pipeline": pipeline,
                    "training_time_sec": round(float(training_time), 6),
                    "evaluation": evaluation,
                }
            )

        selected_candidate = self._select_best_candidate(trained_candidates)

        return selected_candidate, candidate_results

    def _get_candidate_definitions(
        self,
        random_state: int,
        enable_model_comparison: bool,
    ):
        gradient_boosting = (
            "GradientBoosting",
            GradientBoostingClassifier(
                n_estimators=300,
                learning_rate=0.05,
                max_depth=3,
                random_state=random_state,
            ),
        )

        if not enable_model_comparison:
            return [gradient_boosting]

        return [
            gradient_boosting,
            (
                "RandomForest",
                RandomForestClassifier(
                    n_estimators=300,
                    max_depth=None,
                    min_samples_leaf=2,
                    random_state=random_state,
                    n_jobs=-1,
                    class_weight="balanced",
                ),
            ),
            (
                "ExtraTrees",
                ExtraTreesClassifier(
                    n_estimators=300,
                    max_depth=None,
                    min_samples_leaf=2,
                    random_state=random_state,
                    n_jobs=-1,
                    class_weight="balanced",
                ),
            ),
        ]

    def _build_pipeline(self, classifier) -> Pipeline:
        try:
            encoder = OneHotEncoder(
                handle_unknown="ignore",
                sparse_output=False,
            )
        except TypeError:
            encoder = OneHotEncoder(
                handle_unknown="ignore",
                sparse=False,
            )

        preprocessor = ColumnTransformer(
            transformers=[
                (
                    "categorical",
                    encoder,
                    CATEGORICAL_FEATURES,
                ),
                (
                    "numerical",
                    StandardScaler(),
                    NUMERICAL_FEATURES,
                ),
            ],
            remainder="drop",
        )

        return Pipeline(
            steps=[
                ("preprocessor", preprocessor),
                ("classifier", classifier),
            ]
        )

    @staticmethod
    def _select_best_candidate(trained_candidates: list) -> dict:
        return sorted(
            trained_candidates,
            key=lambda candidate: (
                candidate["evaluation"].macro_f1,
                candidate["evaluation"].weighted_f1,
                candidate["evaluation"].accuracy,
            ),
            reverse=True,
        )[0]