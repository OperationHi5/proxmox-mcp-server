# Proxmox VE MCP Server

A Model Context Protocol (MCP) server that provides AI assistants with secure, read-focused access to Proxmox Virtual Environment clusters with guarded power-action capabilities.

## Purpose

This MCP server enables AI agents to monitor and troubleshoot Proxmox VE infrastructure — checking cluster health, node status, VM/container performance, storage utilization, and resource pools. When an issue is identified, the agent can request (with explicit confirmation) a reboot, stop, or start of nodes, VMs, or containers.

## Features

### Cluster Health
- **`pve_cluster_status`** — Overall cluster health: quorum, node membership, cluster name
- **`pve_cluster_resources`** — List all resources across the cluster with optional type filter (vm, storage, node, sdn)
- **`pve_version`** — Quick connectivity and authentication test

### Node Management
- **`pve_list_nodes`** — List all cluster nodes with CPU, memory, uptime
- **`pve_node_status`** — Detailed node info: CPU model, memory, swap, disk, load average, kernel, PVE version
- **`pve_node_tasks`** — Recent task history on a node

### VM (QEMU) Management
- **`pve_list_vms`** — List VMs on a specific node or cluster-wide
- **`pve_vm_status`** — Detailed VM status: CPU, memory, disk I/O, network I/O

### Container (LXC) Management
- **`pve_list_containers`** — List containers on a specific node or cluster-wide
- **`pve_container_status`** — Detailed container status: CPU, memory, swap, disk, network

### Storage
- **`pve_list_storage`** — List storage (node-specific or cluster-wide config)
- **`pve_storage_status`** — Detailed storage status: capacity, usage, type, content types

### Resource Pools
- **`pve_list_pools`** — List all resource pools
- **`pve_pool_status`** — Pool details including member VMs/containers

### Power Actions (Confirmation Required)
- **`pve_reboot_node`** — Reboot a physical node (requires confirm='YES')
- **`pve_reboot_vm`** — Reboot a VM (requires confirm='YES')
- **`pve_reboot_container`** — Reboot a container (requires confirm='YES')
- **`pve_stop_vm`** — Hard stop a VM (requires confirm='YES')
- **`pve_stop_container`** — Hard stop a container (requires confirm='YES')
- **`pve_start_vm`** — Start a stopped VM (requires confirm='YES')
- **`pve_start_container`** — Start a stopped container (requires confirm='YES')

## Prerequisites

- Docker Desktop with MCP Toolkit enabled
- Docker MCP CLI plugin (`docker mcp` command)
- A Proxmox VE cluster with an API token configured

### Creating a Proxmox API Token

1. Log into Proxmox web UI
2. Go to Datacenter → Permissions → API Tokens
3. Add a new token for an existing user (e.g., `monitor@pve!mcp-readonly`)
4. For read-only monitoring, assign `PVEAuditor` role at path `/`
5. For power actions, also assign `PVEVMAdmin` and `PVESysAdmin` as needed
6. Note the Token ID (format: `user@realm!tokenname`) and the Secret (UUID)

## Installation

See the step-by-step instructions provided with the files.

## Usage Examples

In Claude Desktop, you can ask:

- "Check the health of my Proxmox cluster"
- "What's the status of node pve1?"
- "Show me all running VMs across the cluster"
- "How much storage is left on local-zfs?"
- "List recent tasks on pve2"
- "Container 105 seems unresponsive, can you reboot it?"
- "What VMs are in the production pool?"
- "Is my Proxmox connection working?"

## Architecture

```
Claude Desktop → MCP Gateway → Proxmox MCP Server → Proxmox VE API (port 8006)
                                      ↓
                              Docker Desktop Secrets
                    (PVE_HOST, PVE_TOKEN_ID, PVE_TOKEN_SECRET)
```

## Development

### Local Testing

```bash
# Set environment variables for testing
export PVE_HOST="your-proxmox-ip-or-hostname"
export PVE_TOKEN_ID="user@realm!tokenname"
export PVE_TOKEN_SECRET="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
export PVE_VERIFY_SSL="false"

# Run directly
python proxmox_server.py

# Test MCP protocol
echo '{"jsonrpc":"2.0","method":"tools/list","id":1}' | python proxmox_server.py
```

### Adding New Tools

1. Add the function to `proxmox_server.py`
2. Decorate with `@mcp.tool()`
3. Update the catalog entry with the new tool name
4. Rebuild the Docker image

## Troubleshooting

### Tools Not Appearing
- Verify Docker image built successfully
- Check catalog and registry files
- Ensure Claude Desktop config includes custom catalog
- Restart Claude Desktop

### Authentication Errors
- Verify secrets with `docker mcp secret list`
- Ensure Token ID format is `user@realm!tokenname`
- Check that the token has appropriate permissions in Proxmox
- Test connectivity: use `pve_version` tool first

### SSL Certificate Issues
- Self-signed certs: Set `PVE_VERIFY_SSL=false` (default)
- For production, use a valid certificate and set `PVE_VERIFY_SSL=true`

### Connection Timeouts
- Verify the Proxmox host is reachable from Docker container
- Check that port 8006 is not firewalled
- Ensure `PVE_HOST` does not include the protocol prefix

## Security Considerations

- All secrets stored in Docker Desktop secrets — never hardcoded
- API token authentication (no password-based auth)
- Running as non-root user inside Docker
- All power actions require explicit `confirm='YES'` parameter
- SSL verification configurable (defaults to disabled for self-signed certs)
- Sensitive data never logged

## License

MIT License
