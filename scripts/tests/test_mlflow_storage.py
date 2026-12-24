
import tempfile
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient


TRACKING_URI = "http://localhost:5000"
EXPERIMENT_NAME = "infrastructure-validation"


def main():
    mlflow.set_tracking_uri(TRACKING_URI)

    client = MlflowClient(tracking_uri=TRACKING_URI)

    # 1. Get or create experiment
    experiment = client.get_experiment_by_name(EXPERIMENT_NAME)

    if experiment is None:
        experiment_id = client.create_experiment(EXPERIMENT_NAME)
    else:
        experiment_id = experiment.experiment_id

    # 2. Log parameters, metrics and artifact
    with mlflow.start_run(
        experiment_id=experiment_id,
        run_name="storage-integration-test",
    ):
        mlflow.log_param("model", "EfficientNet")
        mlflow.log_param("framework", "PyTorch")

        mlflow.log_metric("accuracy", 0.92)
        mlflow.log_metric("loss", 0.18)

        with tempfile.TemporaryDirectory() as temp_dir:
            artifact = Path(temp_dir) / "validation.txt"

            expected_content = (
                "MLflow artifact storage validation successful."
            )

            artifact.write_text(
                expected_content,
                encoding="utf-8",
            )

            # Upload artifact to MLflow / RustFS
            mlflow.log_artifact(str(artifact))

            run_id = mlflow.active_run().info.run_id

            # 3. Download artifact
            downloaded_path = client.download_artifacts(
                run_id,
                "validation.txt",
                dst_path=temp_dir,
            )

            downloaded_file = Path(downloaded_path)

            # 4. Verify downloaded artifact
            assert downloaded_file.is_file(), (
                f"Downloaded artifact not found: {downloaded_file}"
            )

            actual_content = downloaded_file.read_text(
                encoding="utf-8"
            )

            assert actual_content == expected_content, (
                "Downloaded artifact content does not match."
            )

        # 5. Verify metadata
        run = client.get_run(run_id)

        assert run.data.params["model"] == "EfficientNet"
        assert run.data.params["framework"] == "PyTorch"
        assert run.data.metrics["accuracy"] == 0.92
        assert run.data.metrics["loss"] == 0.18

        print("PASS: Experiment metadata verified.")
        print("PASS: Parameters and metrics verified.")
        print("PASS: Artifact upload and download verified.")
        print(f"Run ID: {run_id}")

    print("\nAll MLflow infrastructure integration checks passed!")


if __name__ == "__main__":
    main()
