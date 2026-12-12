"""Require explicit, pinned approval before loading a real analysis table."""

import json
from pathlib import Path

from src.acquisition.download_datasets import checksum

APPROVALS = ("researcher_1_approval", "researcher_2_approval", "supervisor_approval")
DECISIONS = ("geographic_scope", "survey_indicator", "survey_recall_period", "police_window",
             "exposure_definition", "uncertainty_method")
VALIDATIONS = ("geography", "coverage", "recall", "exposure", "uncertainty", "reconciliation")


def require_approved_release(approval):
    if not isinstance(approval, dict):
        raise PermissionError("A written scientific release is required")
    if (approval.get("scientific_status") != "approved" or approval.get("modelling_release_status") != "approved"
            or approval.get("synthetic") is True or not all(approval.get(key) == "approved" for key in APPROVALS)):
        raise PermissionError("All three written approvals and the scientific release are required")
    evidence = approval.get("approval_evidence")
    validations = approval.get("critical_validations")
    if (not isinstance(evidence, dict) or not all(isinstance(evidence.get(key), str) and evidence[key].strip()
                                                  for key in APPROVALS)
            or not isinstance(validations, dict)
            or not all(validations.get(key) is True for key in VALIDATIONS)
            or not all(approval.get(key) for key in DECISIONS)):
        raise PermissionError("Scientific decisions, cited approvals and critical validations are incomplete")


def checked_release(approval_path, dataset_path):
    if approval_path is None or dataset_path is None:
        raise PermissionError("An approved, checksum-pinned scientific release is required")
    approval = json.loads(Path(approval_path).read_text(encoding="utf-8"))
    require_approved_release(approval)
    if checksum(Path(dataset_path)) != approval.get("dataset_sha256"):
        raise PermissionError("Analysis input differs from the approved dataset digest")
    return approval


def validate_approved_rows(data, approval):
    row_fields = {"geographic_scope": "geographic_scope", "survey_indicator": "survey_indicator",
                  "survey_recall_period": "survey_recall_period", "police_window": "police_window",
                  "exposure_definition": "denominator_vintage"}
    if (data.empty or not data.geo_id.is_unique or not data.candidate_eligible.eq(True).all()
            or not data.scientific_approval_status.eq("approved").all()):
        raise PermissionError("Approved analysis requires unique, explicitly eligible rows")
    for key, field in row_fields.items():
        if not data[field].eq(approval[key]).all():
            raise PermissionError(f"Dataset does not match the approved {key}")
