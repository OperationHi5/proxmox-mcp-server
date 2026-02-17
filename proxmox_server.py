#!/usr/bin/env python3
"""Simple Proxmox VE MCP Server - Monitor and manage Proxmox clusters, nodes, VMs, containers, pools, and storage."""
import os
import sys
import json
import logging
import ssl
from datetime import datetime, timezone
import httpx
from mcp.server.fastmcp import FastMCP

# Configure logging to stderr
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger("proxmox-server")

# Initialize MCP server - NO PROMPT PARAMETER!
mcp = FastMCP("proxmox")

# Configuration from environment
PVE_HOST = os.environ.get("PVE_HOST", "")
PVE_PORT = os.environ.get("PVE_PORT", "8006")
PVE_TOKEN_ID = os.environ.get("PVE_TOKEN_ID", "")
PVE_TOKEN_SECRET = os.environ.get("PVE_TOKEN_SECRET", "")
PVE_VERIFY_SSL = os.environ.get("PVE_VERIFY_SSL", "false").lower() == "true"


# === UTILITY FUNCTIONS ===

def get_base_url():
    """Build the base API URL."""
    if not PVE_HOST.strip():
        return ""
    return f"https://{PVE_HOST}:{PVE_PORT}/api2/json"


def get_auth_header():
    """Build the API token authorization header."""
    if not PVE_TOKEN_ID.strip() or not PVE_TOKEN_SECRET.strip():
        return {}
    return {"Authorization": f"PVEAPIToken={PVE_TOKEN_ID}={PVE_TOKEN_SECRET}"}


def check_config():
    """Return an error string if config is missing, otherwise empty string."""
    if not PVE_HOST.strip():
        return "❌ Error: PVE_HOST is not configured. Set the PVE_HOST environment variable."
    if not PVE_TOKEN_ID.strip():
        return "❌ Error: PVE_TOKEN_ID is not configured. Set the PVE_TOKEN_ID environment variable (format: user@realm!tokenname)."
    if not PVE_TOKEN_SECRET.strip():
        return "❌ Error: PVE_TOKEN_SECRET is not configured. Set the PVE_TOKEN_SECRET environment variable."
    return ""


async def pve_api_get(path: str):
    """Make a GET request to the Proxmox API and return parsed JSON data or error string."""
    config_err = check_config()
    if config_err:
        return config_err

    url = f"{get_base_url()}{path}"
    headers = get_auth_header()

    async with httpx.AsyncClient(verify=PVE_VERIFY_SSL, timeout=30) as client:
        try:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            return response.json().get("data", {})
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return "❌ Authentication failed. Check PVE_TOKEN_ID and PVE_TOKEN_SECRET."
            if e.response.status_code == 403:
                return "❌ Permission denied. The API token lacks the required privileges."
            if e.response.status_code == 404:
                return f"❌ Resource not found: {path}"
            return f"❌ API Error: HTTP {e.response.status_code} on {path}"
        except httpx.ConnectError:
            return f"❌ Connection failed to {PVE_HOST}:{PVE_PORT}. Check PVE_HOST and network connectivity."
        except httpx.TimeoutException:
            return f"⏱️ Request timed out for {path}. The Proxmox host may be unreachable."
        except Exception as e:
            return f"❌ Unexpected error: {str(e)}"


async def pve_api_post(path: str, data: dict = None):
    """Make a POST request to the Proxmox API and return parsed JSON data or error string."""
    config_err = check_config()
    if config_err:
        return config_err

    url = f"{get_base_url()}{path}"
    headers = get_auth_header()

    async with httpx.AsyncClient(verify=PVE_VERIFY_SSL, timeout=30) as client:
        try:
            response = await client.post(url, headers=headers, data=data)
            response.raise_for_status()
            return response.json().get("data", "")
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return "❌ Authentication failed. Check PVE_TOKEN_ID and PVE_TOKEN_SECRET."
            if e.response.status_code == 403:
                return "❌ Permission denied. The API token lacks the required privileges for this action."
            if e.response.status_code == 404:
                return f"❌ Resource not found: {path}"
            return f"❌ API Error: HTTP {e.response.status_code} on {path}"
        except httpx.ConnectError:
            return f"❌ Connection failed to {PVE_HOST}:{PVE_PORT}."
        except httpx.TimeoutException:
            return f"⏱️ Request timed out for {path}."
        except Exception as e:
            return f"❌ Unexpected error: {str(e)}"


def format_bytes(b):
    """Format bytes into human-readable string."""
    if not isinstance(b, (int, float)):
        return str(b)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(b) < 1024.0:
            return f"{b:.1f} {unit}"
        b /= 1024.0
    return f"{b:.1f} PB"


def format_uptime(seconds):
    """Format seconds into human-readable uptime string."""
    if not isinstance(seconds, (int, float)):
        return str(seconds)
    days = int(seconds) // 86400
    hours = (int(seconds) % 86400) // 3600
    minutes = (int(seconds) % 3600) // 60
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    return " ".join(parts) if parts else "< 1m"


def format_percent(value):
    """Format a decimal ratio as a percentage string."""
    if not isinstance(value, (int, float)):
        return str(value)
    return f"{value * 100:.1f}%"


# === MCP TOOLS ===

# --- Cluster Health ---

@mcp.tool()
async def pve_cluster_status() -> str:
    """Get overall Proxmox cluster health status including quorum, node membership, and cluster name."""
    logger.info("Fetching cluster status")
    data = await pve_api_get("/cluster/status")
    if isinstance(data, str):
        return data

    lines = ["📊 Cluster Status\n"]
    for item in data:
        if item.get("type") == "cluster":
            lines.append(f"🏠 Cluster: {item.get('name', 'N/A')}")
            lines.append(f"   Quorum: {'✅ Yes' if item.get('quorate') else '❌ No'}")
            lines.append(f"   Nodes: {item.get('nodes', 'N/A')}")
            lines.append(f"   Version: {item.get('version', 'N/A')}")
        elif item.get("type") == "node":
            status_icon = "🟢" if item.get("online") else "🔴"
            lines.append(f"\n{status_icon} Node: {item.get('name', 'N/A')}")
            lines.append(f"   Online: {'Yes' if item.get('online') else 'No'}")
            lines.append(f"   IP: {item.get('ip', 'N/A')}")
            lines.append(f"   ID: {item.get('nodeid', 'N/A')}")
            if item.get("level"):
                lines.append(f"   Level: {item.get('level')}")

    return "\n".join(lines)


@mcp.tool()
async def pve_cluster_resources(resource_type: str = "") -> str:
    """List all cluster resources with status. Optional type filter: vm, storage, node, sdn."""
    logger.info(f"Fetching cluster resources with type={resource_type}")
    path = "/cluster/resources"
    if resource_type.strip():
        path = f"/cluster/resources?type={resource_type.strip()}"

    data = await pve_api_get(path)
    if isinstance(data, str):
        return data

    if not data:
        return "📊 No resources found matching the filter."

    lines = [f"📊 Cluster Resources{' (type: ' + resource_type.strip() + ')' if resource_type.strip() else ''}\n"]
    for r in sorted(data, key=lambda x: (x.get("type", ""), x.get("name", ""))):
        rtype = r.get("type", "unknown")
        name = r.get("name", r.get("id", "N/A"))
        status = r.get("status", "unknown")
        icon = "🟢" if status == "running" else "🔴" if status == "stopped" else "🟡"

        line = f"{icon} [{rtype}] {name} — {status}"
        if r.get("cpu") is not None:
            line += f" | CPU: {format_percent(r['cpu'])}"
        if r.get("mem") is not None and r.get("maxmem") is not None:
            line += f" | Mem: {format_bytes(r['mem'])}/{format_bytes(r['maxmem'])}"
        if r.get("node"):
            line += f" | Node: {r['node']}"
        if r.get("uptime") is not None:
            line += f" | Up: {format_uptime(r['uptime'])}"
        lines.append(line)

    return "\n".join(lines)


# --- Node Tools ---

@mcp.tool()
async def pve_list_nodes() -> str:
    """List all nodes in the Proxmox cluster with their status, CPU, memory, and uptime."""
    logger.info("Listing cluster nodes")
    data = await pve_api_get("/nodes")
    if isinstance(data, str):
        return data

    if not data:
        return "📊 No nodes found."

    lines = ["📊 Cluster Nodes\n"]
    for node in sorted(data, key=lambda x: x.get("node", "")):
        status = node.get("status", "unknown")
        icon = "🟢" if status == "online" else "🔴"
        lines.append(f"{icon} {node.get('node', 'N/A')} — {status}")
        lines.append(f"   CPU: {format_percent(node.get('cpu', 0))} of {node.get('maxcpu', 'N/A')} cores")
        lines.append(f"   Memory: {format_bytes(node.get('mem', 0))} / {format_bytes(node.get('maxmem', 0))}")
        lines.append(f"   Uptime: {format_uptime(node.get('uptime', 0))}")
        if node.get("disk") is not None:
            lines.append(f"   Disk: {format_bytes(node.get('disk', 0))} / {format_bytes(node.get('maxdisk', 0))}")

    return "\n".join(lines)


@mcp.tool()
async def pve_node_status(node: str = "") -> str:
    """Get detailed status for a specific Proxmox node including CPU, memory, load, kernel, and PVE version."""
    if not node.strip():
        return "❌ Error: node name is required."
    logger.info(f"Fetching status for node {node}")

    data = await pve_api_get(f"/nodes/{node.strip()}/status")
    if isinstance(data, str):
        return data

    lines = [f"📊 Node: {node.strip()}\n"]

    cpu = data.get("cpu", 0)
    cpus = data.get("cpuinfo", {})
    lines.append(f"🖥️  CPU: {format_percent(cpu)} used")
    lines.append(f"   Model: {cpus.get('model', 'N/A')}")
    lines.append(f"   Cores: {cpus.get('cores', 'N/A')} x {cpus.get('sockets', 'N/A')} socket(s)")

    mem = data.get("memory", {})
    lines.append(f"\n💾 Memory: {format_bytes(mem.get('used', 0))} / {format_bytes(mem.get('total', 0))}")
    lines.append(f"   Free: {format_bytes(mem.get('free', 0))}")

    swap = data.get("swap", {})
    lines.append(f"\n🔄 Swap: {format_bytes(swap.get('used', 0))} / {format_bytes(swap.get('total', 0))}")

    rootfs = data.get("rootfs", {})
    lines.append(f"\n📁 Root FS: {format_bytes(rootfs.get('used', 0))} / {format_bytes(rootfs.get('total', 0))}")

    loadavg = data.get("loadavg", [])
    if loadavg:
        lines.append(f"\n⚡ Load Average: {', '.join(str(l) for l in loadavg)}")

    lines.append(f"\n⏱️  Uptime: {format_uptime(data.get('uptime', 0))}")
    lines.append(f"🐧 Kernel: {data.get('kversion', 'N/A')}")

    pve_ver = data.get("pveversion", "N/A")
    lines.append(f"📦 PVE Version: {pve_ver}")

    return "\n".join(lines)


# --- VM (QEMU) Tools ---

@mcp.tool()
async def pve_list_vms(node: str = "") -> str:
    """List all QEMU VMs on a specific node or across the cluster if node is omitted."""
    logger.info(f"Listing VMs for node={node}")

    if node.strip():
        data = await pve_api_get(f"/nodes/{node.strip()}/qemu")
        if isinstance(data, str):
            return data
        vms = [(node.strip(), vm) for vm in data]
    else:
        nodes_data = await pve_api_get("/nodes")
        if isinstance(nodes_data, str):
            return nodes_data
        vms = []
        for n in nodes_data:
            nname = n.get("node", "")
            if n.get("status") != "online":
                continue
            node_vms = await pve_api_get(f"/nodes/{nname}/qemu")
            if isinstance(node_vms, list):
                vms.extend([(nname, vm) for vm in node_vms])

    if not vms:
        return "📊 No VMs found."

    lines = ["📊 QEMU Virtual Machines\n"]
    for nname, vm in sorted(vms, key=lambda x: x[1].get("vmid", 0)):
        status = vm.get("status", "unknown")
        icon = "🟢" if status == "running" else "🔴"
        lines.append(f"{icon} VM {vm.get('vmid', '?')}: {vm.get('name', 'unnamed')} — {status}")
        lines.append(f"   Node: {nname} | CPU: {format_percent(vm.get('cpu', 0))} of {vm.get('cpus', '?')} vCPUs")
        lines.append(f"   Memory: {format_bytes(vm.get('mem', 0))} / {format_bytes(vm.get('maxmem', 0))}")
        if vm.get("uptime"):
            lines.append(f"   Uptime: {format_uptime(vm['uptime'])}")

    return "\n".join(lines)


@mcp.tool()
async def pve_vm_status(node: str = "", vmid: str = "") -> str:
    """Get detailed current status of a specific QEMU VM by node and VMID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    logger.info(f"Fetching VM {vmid} status on {node}")

    data = await pve_api_get(f"/nodes/{node.strip()}/qemu/{vmid.strip()}/status/current")
    if isinstance(data, str):
        return data

    status = data.get("status", "unknown")
    icon = "🟢" if status == "running" else "🔴"
    lines = [f"{icon} VM {vmid.strip()}: {data.get('name', 'unnamed')} — {status}\n"]
    lines.append(f"   Node: {node.strip()}")
    lines.append(f"   VMID: {data.get('vmid', vmid)}")
    lines.append(f"   CPU: {format_percent(data.get('cpu', 0))} of {data.get('cpus', '?')} vCPUs")
    lines.append(f"   Memory: {format_bytes(data.get('mem', 0))} / {format_bytes(data.get('maxmem', 0))}")
    lines.append(f"   Disk Read: {format_bytes(data.get('diskread', 0))}")
    lines.append(f"   Disk Write: {format_bytes(data.get('diskwrite', 0))}")
    lines.append(f"   Net In: {format_bytes(data.get('netin', 0))}")
    lines.append(f"   Net Out: {format_bytes(data.get('netout', 0))}")
    if data.get("uptime"):
        lines.append(f"   Uptime: {format_uptime(data['uptime'])}")
    if data.get("pid"):
        lines.append(f"   PID: {data['pid']}")
    if data.get("qmpstatus"):
        lines.append(f"   QMP Status: {data['qmpstatus']}")

    return "\n".join(lines)


# --- Container (LXC) Tools ---

@mcp.tool()
async def pve_list_containers(node: str = "") -> str:
    """List all LXC containers on a specific node or across the cluster if node is omitted."""
    logger.info(f"Listing containers for node={node}")

    if node.strip():
        data = await pve_api_get(f"/nodes/{node.strip()}/lxc")
        if isinstance(data, str):
            return data
        cts = [(node.strip(), ct) for ct in data]
    else:
        nodes_data = await pve_api_get("/nodes")
        if isinstance(nodes_data, str):
            return nodes_data
        cts = []
        for n in nodes_data:
            nname = n.get("node", "")
            if n.get("status") != "online":
                continue
            node_cts = await pve_api_get(f"/nodes/{nname}/lxc")
            if isinstance(node_cts, list):
                cts.extend([(nname, ct) for ct in node_cts])

    if not cts:
        return "📊 No containers found."

    lines = ["📊 LXC Containers\n"]
    for nname, ct in sorted(cts, key=lambda x: x[1].get("vmid", 0)):
        status = ct.get("status", "unknown")
        icon = "🟢" if status == "running" else "🔴"
        lines.append(f"{icon} CT {ct.get('vmid', '?')}: {ct.get('name', 'unnamed')} — {status}")
        lines.append(f"   Node: {nname} | CPU: {format_percent(ct.get('cpu', 0))} of {ct.get('cpus', '?')} vCPUs")
        lines.append(f"   Memory: {format_bytes(ct.get('mem', 0))} / {format_bytes(ct.get('maxmem', 0))}")
        lines.append(f"   Disk: {format_bytes(ct.get('disk', 0))} / {format_bytes(ct.get('maxdisk', 0))}")
        if ct.get("uptime"):
            lines.append(f"   Uptime: {format_uptime(ct['uptime'])}")

    return "\n".join(lines)


@mcp.tool()
async def pve_container_status(node: str = "", vmid: str = "") -> str:
    """Get detailed current status of a specific LXC container by node and VMID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    logger.info(f"Fetching container {vmid} status on {node}")

    data = await pve_api_get(f"/nodes/{node.strip()}/lxc/{vmid.strip()}/status/current")
    if isinstance(data, str):
        return data

    status = data.get("status", "unknown")
    icon = "🟢" if status == "running" else "🔴"
    lines = [f"{icon} CT {vmid.strip()}: {data.get('name', 'unnamed')} — {status}\n"]
    lines.append(f"   Node: {node.strip()}")
    lines.append(f"   VMID: {data.get('vmid', vmid)}")
    lines.append(f"   CPU: {format_percent(data.get('cpu', 0))} of {data.get('cpus', '?')} vCPUs")
    lines.append(f"   Memory: {format_bytes(data.get('mem', 0))} / {format_bytes(data.get('maxmem', 0))}")
    lines.append(f"   Swap: {format_bytes(data.get('swap', 0))} / {format_bytes(data.get('maxswap', 0))}")
    lines.append(f"   Disk: {format_bytes(data.get('disk', 0))} / {format_bytes(data.get('maxdisk', 0))}")
    lines.append(f"   Net In: {format_bytes(data.get('netin', 0))}")
    lines.append(f"   Net Out: {format_bytes(data.get('netout', 0))}")
    if data.get("uptime"):
        lines.append(f"   Uptime: {format_uptime(data['uptime'])}")
    if data.get("pid"):
        lines.append(f"   PID: {data['pid']}")

    return "\n".join(lines)


# --- Storage Tools ---

@mcp.tool()
async def pve_list_storage(node: str = "") -> str:
    """List storage resources. If node is specified, shows storage on that node; otherwise shows cluster-wide storage config."""
    logger.info(f"Listing storage for node={node}")

    if node.strip():
        data = await pve_api_get(f"/nodes/{node.strip()}/storage")
    else:
        data = await pve_api_get("/storage")
    if isinstance(data, str):
        return data

    if not data:
        return "📊 No storage found."

    lines = ["📊 Storage\n"]
    for s in sorted(data, key=lambda x: x.get("storage", "")):
        active = s.get("active")
        enabled = s.get("enabled", s.get("disable", 0) == 0)
        icon = "🟢" if (active or enabled) else "🔴"
        line = f"{icon} {s.get('storage', 'N/A')} — type: {s.get('type', 'N/A')}"
        if s.get("content"):
            line += f" | content: {s['content']}"
        if s.get("used") is not None and s.get("total") is not None:
            line += f" | {format_bytes(s['used'])} / {format_bytes(s['total'])}"
        elif s.get("used_fraction") is not None:
            line += f" | {format_percent(s['used_fraction'])} used"
        lines.append(line)

    return "\n".join(lines)


@mcp.tool()
async def pve_storage_status(node: str = "", storage: str = "") -> str:
    """Get detailed status of a specific storage resource on a node."""
    if not node.strip() or not storage.strip():
        return "❌ Error: both node and storage name are required."
    logger.info(f"Fetching storage {storage} status on {node}")

    data = await pve_api_get(f"/nodes/{node.strip()}/storage/{storage.strip()}/status")
    if isinstance(data, str):
        return data

    active = data.get("active")
    icon = "🟢" if active else "🔴"
    lines = [f"{icon} Storage: {storage.strip()} on {node.strip()}\n"]
    lines.append(f"   Type: {data.get('type', 'N/A')}")
    lines.append(f"   Active: {'Yes' if active else 'No'}")
    lines.append(f"   Enabled: {'Yes' if data.get('enabled', True) else 'No'}")
    lines.append(f"   Content: {data.get('content', 'N/A')}")
    lines.append(f"   Total: {format_bytes(data.get('total', 0))}")
    lines.append(f"   Used: {format_bytes(data.get('used', 0))}")
    lines.append(f"   Available: {format_bytes(data.get('avail', 0))}")
    if data.get("used_fraction") is not None:
        lines.append(f"   Usage: {format_percent(data['used_fraction'])}")
    if data.get("shared") is not None:
        lines.append(f"   Shared: {'Yes' if data['shared'] else 'No'}")

    return "\n".join(lines)


# --- Pool Tools ---

@mcp.tool()
async def pve_list_pools() -> str:
    """List all resource pools in the Proxmox cluster."""
    logger.info("Listing pools")
    data = await pve_api_get("/pools")
    if isinstance(data, str):
        return data

    if not data:
        return "📊 No pools found."

    lines = ["📊 Resource Pools\n"]
    for pool in sorted(data, key=lambda x: x.get("poolid", "")):
        lines.append(f"🏊 {pool.get('poolid', 'N/A')}")
        if pool.get("comment"):
            lines.append(f"   Comment: {pool['comment']}")

    return "\n".join(lines)


@mcp.tool()
async def pve_pool_status(poolid: str = "") -> str:
    """Get detailed information about a specific resource pool including its members."""
    if not poolid.strip():
        return "❌ Error: poolid is required."
    logger.info(f"Fetching pool {poolid}")

    data = await pve_api_get(f"/pools/{poolid.strip()}")
    if isinstance(data, str):
        return data

    lines = [f"🏊 Pool: {poolid.strip()}\n"]
    if data.get("comment"):
        lines.append(f"   Comment: {data['comment']}")

    members = data.get("members", [])
    if not members:
        lines.append("\n   No members in this pool.")
    else:
        lines.append(f"\n   Members ({len(members)}):")
        for m in members:
            mtype = m.get("type", "unknown")
            status = m.get("status", "unknown")
            icon = "🟢" if status == "running" else "🔴" if status == "stopped" else "🟡"
            lines.append(f"   {icon} [{mtype}] {m.get('name', 'N/A')} (ID: {m.get('vmid', m.get('id', 'N/A'))}) — {status}")
            if m.get("node"):
                lines.append(f"      Node: {m['node']}")

    return "\n".join(lines)


# --- Task Tools ---

@mcp.tool()
async def pve_node_tasks(node: str = "", limit: str = "10") -> str:
    """List recent tasks on a specific node. Shows task type, status, and timing."""
    if not node.strip():
        return "❌ Error: node name is required."
    logger.info(f"Fetching tasks for node {node}")

    try:
        limit_int = int(limit) if limit.strip() else 10
    except ValueError:
        return f"❌ Error: Invalid limit value: {limit}"

    data = await pve_api_get(f"/nodes/{node.strip()}/tasks?limit={limit_int}")
    if isinstance(data, str):
        return data

    if not data:
        return f"📊 No recent tasks on {node.strip()}."

    lines = [f"📊 Recent Tasks on {node.strip()} (showing {min(limit_int, len(data))})\n"]
    for task in data[:limit_int]:
        status = task.get("status", "unknown")
        icon = "✅" if status == "OK" else "❌" if "error" in status.lower() or "fail" in status.lower() else "🔄"
        ttype = task.get("type", "N/A")
        user = task.get("user", "N/A")
        starttime = task.get("starttime", 0)
        start_str = datetime.fromtimestamp(starttime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC") if starttime else "N/A"
        lines.append(f"{icon} {ttype} — {status}")
        lines.append(f"   User: {user} | Started: {start_str}")
        if task.get("endtime"):
            duration = task["endtime"] - starttime
            lines.append(f"   Duration: {format_uptime(duration)}")
        if task.get("id"):
            lines.append(f"   Target: {task['id']}")

    return "\n".join(lines)


# --- Reboot / Power Action Tools ---
# These require explicit confirmation from the agent/user before execution.

@mcp.tool()
async def pve_reboot_node(node: str = "", confirm: str = "") -> str:
    """Request a reboot of a Proxmox node. Requires confirm='YES' to proceed. Returns the task UPID."""
    if not node.strip():
        return "❌ Error: node name is required."
    if confirm.strip() != "YES":
        return f"⚠️ Reboot of node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'. This will reboot the physical host and all running guests on it."
    logger.info(f"Rebooting node {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/status", {"command": "reboot"})
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Reboot initiated for node '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_reboot_vm(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Request a reboot of a QEMU VM. Requires confirm='YES' to proceed. Returns the task UPID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ Reboot of VM {vmid.strip()} on node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'."
    logger.info(f"Rebooting VM {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/qemu/{vmid.strip()}/status/reboot")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Reboot initiated for VM {vmid.strip()} on '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_reboot_container(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Request a reboot of an LXC container. Requires confirm='YES' to proceed. Returns the task UPID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ Reboot of container {vmid.strip()} on node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'."
    logger.info(f"Rebooting container {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/lxc/{vmid.strip()}/status/reboot")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Reboot initiated for container {vmid.strip()} on '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_stop_vm(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Request a hard stop of a QEMU VM. Requires confirm='YES' to proceed. Use only when graceful reboot fails."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ HARD STOP of VM {vmid.strip()} on node '{node.strip()}' requested but NOT executed. This is equivalent to pulling the power cord. To confirm, call again with confirm='YES'."
    logger.info(f"Stopping VM {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/qemu/{vmid.strip()}/status/stop")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Hard stop initiated for VM {vmid.strip()} on '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_stop_container(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Request a hard stop of an LXC container. Requires confirm='YES' to proceed. Use only when graceful reboot fails."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ HARD STOP of container {vmid.strip()} on node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'."
    logger.info(f"Stopping container {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/lxc/{vmid.strip()}/status/stop")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Hard stop initiated for container {vmid.strip()} on '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_start_vm(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Start a stopped QEMU VM. Requires confirm='YES' to proceed. Returns the task UPID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ Start of VM {vmid.strip()} on node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'."
    logger.info(f"Starting VM {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/qemu/{vmid.strip()}/status/start")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Start initiated for VM {vmid.strip()} on '{node.strip()}'. Task: {data}"


@mcp.tool()
async def pve_start_container(node: str = "", vmid: str = "", confirm: str = "") -> str:
    """Start a stopped LXC container. Requires confirm='YES' to proceed. Returns the task UPID."""
    if not node.strip() or not vmid.strip():
        return "❌ Error: both node and vmid are required."
    if confirm.strip() != "YES":
        return f"⚠️ Start of container {vmid.strip()} on node '{node.strip()}' requested but NOT executed. To confirm, call again with confirm='YES'."
    logger.info(f"Starting container {vmid} on {node}")

    data = await pve_api_post(f"/nodes/{node.strip()}/lxc/{vmid.strip()}/status/start")
    if isinstance(data, str) and data.startswith("❌"):
        return data
    return f"⚡ Start initiated for container {vmid.strip()} on '{node.strip()}'. Task: {data}"


# --- Version / Connectivity Test ---

@mcp.tool()
async def pve_version() -> str:
    """Get the Proxmox VE API version. Useful as a quick connectivity and authentication test."""
    logger.info("Fetching PVE version")
    data = await pve_api_get("/version")
    if isinstance(data, str):
        return data

    lines = ["🌐 Proxmox VE API Connection Test\n"]
    lines.append(f"   Host: {PVE_HOST}:{PVE_PORT}")
    lines.append(f"   Version: {data.get('version', 'N/A')}")
    lines.append(f"   Release: {data.get('release', 'N/A')}")
    lines.append(f"   Repo ID: {data.get('repoid', 'N/A')}")
    lines.append(f"\n✅ Connection successful!")

    return "\n".join(lines)


# === SERVER STARTUP ===
if __name__ == "__main__":
    logger.info("Starting Proxmox VE MCP server...")

    if not PVE_HOST:
        logger.warning("PVE_HOST not set — tools will return errors until configured")
    if not PVE_TOKEN_ID:
        logger.warning("PVE_TOKEN_ID not set")
    if not PVE_TOKEN_SECRET:
        logger.warning("PVE_TOKEN_SECRET not set")

    try:
        mcp.run(transport='stdio')
    except Exception as e:
        logger.error(f"Server error: {e}", exc_info=True)
        sys.exit(1)
