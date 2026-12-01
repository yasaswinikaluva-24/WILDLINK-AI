"""CLI script to generate synthetic risk data, train RandomForest model, and print evaluation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.ai.risk_model import train_and_save_risk_model
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train and evaluate the WILDLINK AI Module 2 collision risk model."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=settings.synthetic_risk_dataset_path,
        help="Path to CSV dataset (defaults to synthetic development dataset).",
    )
    parser.add_argument(
        "--model-out",
        type=Path,
        default=settings.risk_model_path,
        help="Output path for trained .joblib pipeline.",
    )
    parser.add_argument(
        "--meta-out",
        type=Path,
        default=settings.risk_model_metadata_path,
        help="Output path for model metadata & evaluation JSON.",
    )
    args = parser.parse_args()

    bundle = train_and_save_risk_model(
        dataset_path=args.dataset,
        model_path=args.model_out,
        metadata_path=args.meta_out,
        generate_if_missing=True,
    )

    summary = {
        "model_version": bundle.model_version,
        "data_source": bundle.data_source,
        "is_synthetic_model": bundle.is_synthetic_model,
        "evaluation_metrics": bundle.evaluation_metrics,
        "feature_importances": bundle.feature_importances,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
