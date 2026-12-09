from typing import Any, Dict, Optional

from app.artifact_manager import ArtifactManager
from app.database import DeploymentRepository
from app.root_cause_client import RootCauseClient
from app.schemas import (
    ArtifactValidation,
    DeploymentRequest,
    DeploymentResponse,
    ModelRegistryRecord,
    RollbackRequest,
    RootCauseCallResult,
)


class DeploymentService:
    def __init__(
        self,
        repository: DeploymentRepository,
        artifact_manager: ArtifactManager,
        root_cause_client: RootCauseClient,
    ) -> None:
        self.repository = repository
        self.artifact_manager = artifact_manager
        self.root_cause_client = root_cause_client

    def get_active_model(self) -> Optional[ModelRegistryRecord]:
        active_model = self.repository.fetch_latest_active_model()

        if active_model is None:
            return None

        return ModelRegistryRecord(**active_model)

    def deploy(self, request: DeploymentRequest) -> DeploymentResponse:
        model_record = self._resolve_model_for_deployment(
            model_version=request.model_version,
        )

        return self._deploy_model_record(
            model_record=model_record,
            action="DEPLOY",
            deployed_by=request.deployed_by,
            notes=request.notes,
            force=request.force,
            verify_after_reload=request.verify_after_reload,
        )

    def rollback(self, request: RollbackRequest) -> DeploymentResponse:
        if request.model_version:
            model_record = self.repository.fetch_model_by_version(
                request.model_version,
            )

            if model_record is None:
                raise ValueError(
                    f"Rollback model version {request.model_version} was not found."
                )
        else:
            current_health = self.root_cause_client.health()
            current_version = None

            if current_health.success:
                current_version = current_health.response.get("model_version")

            previous_deployment = self.repository.fetch_previous_successful_deployment(
                current_model_version=current_version,
            )

            if previous_deployment is None:
                raise ValueError("No previous successful deployment was found.")

            model_record = self.repository.fetch_model_by_version(
                previous_deployment["model_version"],
            )

            if model_record is None:
                raise ValueError(
                    f"Previous model version {previous_deployment['model_version']} was not found in registry."
                )

        return self._deploy_model_record(
            model_record=model_record,
            action="ROLLBACK",
            deployed_by=request.deployed_by,
            notes=request.notes,
            force=request.force,
            verify_after_reload=request.verify_after_reload,
        )

    def _resolve_model_for_deployment(
        self,
        model_version: Optional[str],
    ) -> Dict[str, Any]:
        if model_version:
            model_record = self.repository.fetch_model_by_version(model_version)

            if model_record is None:
                raise ValueError(f"Model version {model_version} was not found.")

            return model_record

        active_model = self.repository.fetch_latest_active_model()

        if active_model is None:
            raise ValueError("No ACTIVE model was found in model_registry.")

        return active_model

    def _deploy_model_record(
        self,
        model_record: Dict[str, Any],
        action: str,
        deployed_by: Optional[str],
        notes: Optional[str],
        force: bool,
        verify_after_reload: bool,
    ) -> DeploymentResponse:
        model_version = model_record.get("model_version")
        model_name = model_record.get("model_name")
        registry_id = model_record.get("id")

        status = str(model_record.get("status") or "").upper()

        status_error = self._validate_status_for_action(
            status=status,
            action=action,
            force=force,
        )

        if status_error:
            empty_call = RootCauseCallResult(success=False, response={})

            deployment_log = self.repository.insert_deployment_history(
                model_version=model_version,
                model_name=model_name,
                registry_id=registry_id,
                deployment_status="FAILED",
                deployment_action=action,
                root_cause_reload_success=False,
                root_cause_health_success=False,
                root_cause_reported_version=None,
                root_cause_reported_model_name=None,
                manifest_path=None,
                error_message=status_error,
                artifacts={},
                reload_response={},
                health_response={},
                deployed_by=deployed_by,
                notes=notes,
            )

            return DeploymentResponse(
                status="FAILED",
                message=status_error,
                action=action,
                model_version=model_version,
                model_name=model_name,
                registry_record=ModelRegistryRecord(**model_record),
                artifact_validation=None,
                manifest_written={},
                root_cause_reload=empty_call,
                root_cause_health=empty_call,
                deployment_log=deployment_log,
            )

        artifact_validation = self.artifact_manager.validate_artifacts(model_record)

        if not artifact_validation.valid:
            error_message = "Model artifacts are missing. Deployment cannot continue."

            empty_call = RootCauseCallResult(success=False, response={})

            deployment_log = self.repository.insert_deployment_history(
                model_version=model_version,
                model_name=model_name,
                registry_id=registry_id,
                deployment_status="FAILED",
                deployment_action=action,
                root_cause_reload_success=False,
                root_cause_health_success=False,
                root_cause_reported_version=None,
                root_cause_reported_model_name=None,
                manifest_path=None,
                error_message=error_message,
                artifacts={
                    "missing_keys": artifact_validation.missing_keys,
                    "missing_paths": artifact_validation.missing_paths,
                    "resolved_paths": artifact_validation.resolved_paths,
                },
                reload_response={},
                health_response={},
                deployed_by=deployed_by,
                notes=notes,
            )

            return DeploymentResponse(
                status="FAILED",
                message=error_message,
                action=action,
                model_version=model_version,
                model_name=model_name,
                registry_record=ModelRegistryRecord(**model_record),
                artifact_validation=artifact_validation,
                manifest_written={},
                root_cause_reload=empty_call,
                root_cause_health=empty_call,
                deployment_log=deployment_log,
            )

        manifest = self.artifact_manager.build_deployment_manifest(
            model_record=model_record,
            artifact_validation=artifact_validation,
        )

        manifest_result = self.artifact_manager.write_deployment_manifest(manifest)

        reload_result = self.root_cause_client.reload_model()

        if verify_after_reload:
            health_result = self.root_cause_client.health()
        else:
            health_result = RootCauseCallResult(
                success=True,
                status_code=None,
                response={},
                error=None,
            )

        reported_version = health_result.response.get("model_version")
        reported_model_name = health_result.response.get("model_name")

        version_matches = (
            not verify_after_reload
            or (
                health_result.success
                and str(reported_version) == str(model_version)
            )
        )

        deployment_success = reload_result.success and version_matches

        if deployment_success:
            deployment_status = "SUCCESS"
            message = (
                f"Model {model_version} deployed successfully."
                if action == "DEPLOY"
                else f"Rollback to model {model_version} completed successfully."
            )
            error_message = None
        else:
            deployment_status = "FAILED"
            message = "Deployment failed during Root Cause Agent reload or health verification."
            error_message = self._build_error_message(
                reload_result=reload_result,
                health_result=health_result,
                expected_version=model_version,
                reported_version=reported_version,
            )

        deployment_log = self.repository.insert_deployment_history(
            model_version=model_version,
            model_name=model_name,
            registry_id=registry_id,
            deployment_status=deployment_status,
            deployment_action=action,
            root_cause_reload_success=reload_result.success,
            root_cause_health_success=health_result.success,
            root_cause_reported_version=reported_version,
            root_cause_reported_model_name=reported_model_name,
            manifest_path=manifest_result.get("manifest_path"),
            error_message=error_message,
            artifacts=artifact_validation.resolved_paths,
            reload_response=reload_result.response,
            health_response=health_result.response,
            deployed_by=deployed_by,
            notes=notes,
        )

        return DeploymentResponse(
            status=deployment_status,
            message=message,
            action=action,
            model_version=model_version,
            model_name=model_name,
            registry_record=ModelRegistryRecord(**model_record),
            artifact_validation=artifact_validation,
            manifest_written=manifest_result,
            root_cause_reload=reload_result,
            root_cause_health=health_result,
            deployment_log=deployment_log,
        )

    @staticmethod
    def _validate_status_for_action(
        status: str,
        action: str,
        force: bool,
    ) -> Optional[str]:
        if action == "DEPLOY":
            if status == "ACTIVE":
                return None

            if force and status == "APPROVED":
                return None

            return (
                "Only ACTIVE models can be deployed. "
                f"Found status={status}. Promote the model first."
            )

        if action == "ROLLBACK":
            if status in {"ACTIVE", "APPROVED", "ARCHIVED"}:
                return None

            if force:
                return None

            return (
                "Rollback can only target ACTIVE, APPROVED or ARCHIVED models. "
                f"Found status={status}."
            )

        return f"Unsupported deployment action: {action}"

    @staticmethod
    def _build_error_message(
        reload_result: RootCauseCallResult,
        health_result: RootCauseCallResult,
        expected_version: str,
        reported_version: Optional[str],
    ) -> str:
        errors = []

        if not reload_result.success:
            errors.append(f"Reload failed: {reload_result.error}")

        if not health_result.success:
            errors.append(f"Health check failed: {health_result.error}")

        if reported_version and str(reported_version) != str(expected_version):
            errors.append(
                f"Health check returned model_version={reported_version}, expected={expected_version}."
            )

        if not errors:
            errors.append("Unknown deployment verification error.")

        return " ".join(errors)