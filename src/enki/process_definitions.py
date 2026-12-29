"""Verify the standalone process tables against the shipped compute catalogs."""

from pathlib import Path
import tomllib

from . import process_context, runtime


def check_process_definitions(root):
    if set(runtime.PIPELINES) != process_context.PROCESSES:
        raise ValueError("Runtime and process context select different pipelines.")
    if runtime.SECURITY_PIPELINES != process_context.SECURITY:
        raise ValueError("Runtime and process context allow security review on different pipelines.")
    for pipeline, command in runtime.PIPELINES.items():
        expected = "full" if pipeline in process_context.MILESTONE else pipeline
        if command != expected:
            raise ValueError(f"Different command markers for {pipeline}.")
    for subtype, roles in process_context.REVIEW_ROLES.items():
        workflow = runtime.Workflow("review", subtype, False)
        if set(workflow.standalone).intersection(runtime.ROLES) != roles:
            raise ValueError(f"Different review roles for subtype {subtype}.")
    catalog_root = Path(root) / "flows/agent-pipeline/templates"
    with (catalog_root / "docs/llm/pipeline-profiles.toml").open("rb") as stream:
        pipelines = tomllib.load(stream)["pipelines"]
    if pipelines.keys() != process_context.PROCESSES:
        raise ValueError("The pipeline catalog and Coordinator process routes differ.")
    expected_roles = runtime.ROLES | {"coordinator"}
    if {role for entry in pipelines.values() for role in entry["defaults"]} != expected_roles:
        raise ValueError("The pipeline catalog and Coordinator role inventory differ.")
    for pipeline, config in pipelines.items():
        roles = config["defaults"].keys()
        if ("security-reviewer" in roles) != (pipeline == "review" or pipeline in process_context.SECURITY):
            raise ValueError(f"Inconsistent security review availability for {pipeline}.")
        if pipeline == "review" and roles != {"coordinator", *process_context.REVIEW_ROLES["full"]}:
            raise ValueError("The configured standalone review roles differ from the review routes.")
        for role in roles:
            for host in process_context.HOST_LAUNCH:
                process_context.resolve_profile(catalog_root, pipeline, role, host)
