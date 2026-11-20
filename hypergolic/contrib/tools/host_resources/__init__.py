"""Read-only host load views: processes, per-sandbox docker stats, the server process."""
from hypergolic.contrib import contrib_path
from hypergolic.contrib.tools.host_resources.docker import host_docker_tool
from hypergolic.contrib.tools.host_resources.host import host_processes_tool
from hypergolic.contrib.tools.host_resources.server import server_process_tool
from hypergolic.harness.primitives.bundles import Skill

host_resources_skill = Skill(
    id="host-resources",
    name="Host Resources",
    description=(
        "Diagnose high host CPU or RAM across processes, sandboxes, and the server. "
        "Activate when the machine is slow or the fan runs"
    ),
    tags=["host", "resources", "cpu", "memory", "fan", "slow", "docker", "orbstack", "performance", "diagnose"],
    prompt_path=contrib_path("prompts/skills/host-resources.md"),
    tools=[host_processes_tool, host_docker_tool, server_process_tool],
)

__all__ = ["host_resources_skill"]
