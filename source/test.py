#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ttool.py - Performance test suite for topo4.py

Targets taken from the project PDF:
- throughput
- delay
- jitter
- packet loss
- impact of Flat / 3-Tier / Leaf-Spine LAN architectures
- MPLS forwarding and traffic isolation
- MPLS/L3VPN vs traditional IP routing comparison

Outputs are written to ./results/ as PNG, CSV, JSON, and TXT snapshots.
"""

import csv
import json
import os
import re
import shlex
import sys
import time
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np


RESULT_DIR = "./results"
os.makedirs(RESULT_DIR, exist_ok=True)
TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
NEXT_IPERF_PORT = 52010
SETUP_CONVERGENCE_WAIT = 90

ARCH_COLORS = {
    "Flat": "#1f77b4",
    "3-Tier": "#2ca02c",
    "Leaf-Spine": "#ff7f0e",
    "MPLS": "#8e44ad",
}

SCOPE_COLORS = {
    "intranet": "#00897B",
    "extranet": "#8E24AA",
}

HOST_GROUPS = {
    "Flat": ["staff_pc1", "staff_pc2", "staff_pc3"],
    "3-Tier": ["hq_pc1", "hq_pc2", "admin_pc1", "admin_pc2", "guest_pc1", "guest_pc2"],
    "Leaf-Spine": ["dns_srv1", "dns_srv2", "db_srv1", "db_srv2", "web_srv1", "web_srv2"],
}

HOST_TO_ARCH = {
    host: arch
    for arch, hosts in HOST_GROUPS.items()
    for host in hosts
}

CONNECTIVITY_GROUP_ORDER = [
    "Flat intranet",
    "3-Tier intranet",
    "Leaf-Spine intranet",
    "Flat <-> 3-Tier extranet",
    "Flat <-> Leaf-Spine extranet",
    "3-Tier <-> Leaf-Spine extranet",
]

LATENCY_GROUPS = [
    {
        "id": "flat_intranet",
        "label": "Flat intranet",
        "scope": "intranet",
        "architecture": "Flat",
        "pairs": [("staff_pc1", "staff_pc2"), ("staff_pc1", "staff_pc3")],
    },
    {
        "id": "tier3_intranet",
        "label": "3-Tier intranet",
        "scope": "intranet",
        "architecture": "3-Tier",
        "pairs": [("hq_pc1", "guest_pc2"), ("admin_pc1", "guest_pc1")],
    },
    {
        "id": "leaf_intranet",
        "label": "Leaf-Spine intranet",
        "scope": "intranet",
        "architecture": "Leaf-Spine",
        "pairs": [("dns_srv1", "db_srv2")],
    },
    {
        "id": "flat_tier_extranet",
        "label": "Flat <-> 3-Tier extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "pairs": [("staff_pc1", "hq_pc1"), ("staff_pc2", "guest_pc1")],
    },
    {
        "id": "flat_leaf_extranet",
        "label": "Flat <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "pairs": [("staff_pc1", "dns_srv1"), ("staff_pc3", "web_srv1")],
    },
    {
        "id": "tier_leaf_extranet",
        "label": "3-Tier <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "pairs": [("hq_pc1", "web_srv1"), ("guest_pc2", "dns_srv2")],
    },
]

THROUGHPUT_GROUPS = [

    {
        "id": "flat_intranet",
        "label": "Flat intranet",
        "scope": "intranet",
        "architecture": "Flat",
        "server": "staff_pc2",
        "client": "staff_pc1",
        "port": 5201,
        "candidates": [
            ("staff_pc1", "staff_pc2"),
            ("staff_pc2", "staff_pc3"),
        ],
    },
    {
        "id": "tier3_intranet",
        "label": "3-Tier intranet",
        "scope": "intranet",
        "architecture": "3-Tier",
        "server": "guest_pc2",
        "client": "hq_pc1",
        "port": 5202,
        "candidates": [
            ("hq_pc1", "guest_pc2"),
            ("admin_pc1", "guest_pc1"),
        ],
    },
    {
        "id": "leaf_intranet",
        "label": "Leaf-Spine intranet",
        "scope": "intranet",
        "architecture": "Leaf-Spine",
        "server": "web_srv2",
        "client": "dns_srv1",
        "port": 5203,
        "candidates": [
            ("dns_srv1", "web_srv2"),
            ("db_srv1", "web_srv1"),
        ],
    },
    {
        "id": "flat_tier_extranet",
        "label": "Flat <-> 3-Tier extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "server": "hq_pc1",
        "client": "staff_pc1",
        "port": 5501,
        "candidates": [
            ("staff_pc1", "hq_pc1"),
            ("staff_pc2", "guest_pc1"),
            ("staff_pc3", "admin_pc1"),
        ],
    },
    {
        "id": "flat_leaf_extranet",
        "label": "Flat <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "server": "dns_srv1",
        "client": "staff_pc1",
        "port": 5502,
        "candidates": [
            ("staff_pc1", "dns_srv1"),
            ("staff_pc3", "web_srv1"),
            ("staff_pc2", "db_srv2"),
        ],
    },
    {
        "id": "tier_leaf_extranet",
        "label": "3-Tier <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "server": "web_srv1",
        "client": "hq_pc1",
        "port": 5504,
        "candidates": [
            ("guest_pc2", "dns_srv2"),
            ("hq_pc1", "web_srv1"),
            ("admin_pc1", "web_srv2"),
            ("hq_pc2", "db_srv1"),
        ],
    },

]

LOAD_CASES = [
    {
        "label": "Flat intranet",
        "scope": "intranet",
        "architecture": "Flat",
        "src": "staff_pc1",
        "dst": "staff_pc3",
    },
    {
        "label": "3-Tier intranet",
        "scope": "intranet",
        "architecture": "3-Tier",
        "src": "hq_pc1",
        "dst": "guest_pc2",
    },
    {
        "label": "Leaf-Spine intranet",
        "scope": "intranet",
        "architecture": "Leaf-Spine",
        "src": "dns_srv1",
        "dst": "web_srv2",
    },
    {
        "label": "Flat <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "src": "staff_pc1",
        "dst": "web_srv1",
    },
]

LOAD_STEPS = [20, 60, 120, 200]

CONCURRENCY_FLOWS = {
    "Flat": [
        {"server": "staff_pc2", "client": "staff_pc1"},
        {"server": "staff_pc3", "client": "staff_pc1"},
        {"server": "staff_pc3", "client": "staff_pc2"},
    ],
    "3-Tier": [
        {"server": "hq_pc2", "client": "hq_pc1"},
        {"server": "guest_pc2", "client": "hq_pc1"},
        {"server": "admin_pc2", "client": "guest_pc1"},
    ],
    "Leaf-Spine": [
        {"server": "dns_srv2", "client": "dns_srv1"},
        {"server": "web_srv2", "client": "dns_srv1"},
        {"server": "db_srv2", "client": "web_srv1"},
    ],
    "MPLS": [
        {"server": "hq_pc1", "client": "staff_pc1"},
        {"server": "dns_srv1", "client": "guest_pc1"},
        {"server": "staff_pc3", "client": "web_srv1"},
    ],
}

TEST4_MULTIFLOW_GROUPS = [
    {
        "id": "flat_intranet",
        "label": "Flat intranet",
        "scope": "intranet",
        "architecture": "Flat",
        "flows": [
            {"client": "staff_pc1", "server": "staff_pc2"},
            {"client": "staff_pc1", "server": "staff_pc3"},
            {"client": "staff_pc2", "server": "staff_pc3"},
        ],
    },
    {
        "id": "tier3_intranet",
        "label": "3-Tier intranet",
        "scope": "intranet",
        "architecture": "3-Tier",
        "flows": [
            {"client": "hq_pc1", "server": "guest_pc2"},
            {"client": "admin_pc1", "server": "guest_pc1"},
            {"client": "hq_pc2", "server": "admin_pc2"},
        ],
    },
    {
        "id": "leaf_intranet",
        "label": "Leaf-Spine intranet",
        "scope": "intranet",
        "architecture": "Leaf-Spine",
        "flows": [
            {"client": "dns_srv1", "server": "web_srv2"},
            {"client": "db_srv1", "server": "web_srv1"},
            {"client": "dns_srv2", "server": "db_srv2"},
        ],
    },
    {
        "id": "flat_tier_extranet",
        "label": "Flat <-> 3-Tier extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "flows": [
            {"client": "staff_pc1", "server": "hq_pc1"},
            {"client": "staff_pc2", "server": "guest_pc1"},
            {"client": "staff_pc3", "server": "admin_pc1"},
        ],
    },
    {
        "id": "flat_leaf_extranet",
        "label": "Flat <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "flows": [
            {"client": "staff_pc1", "server": "dns_srv1"},
            {"client": "staff_pc2", "server": "db_srv2"},
            {"client": "staff_pc3", "server": "web_srv1"},
        ],
    },
    {
        "id": "tier_leaf_extranet",
        "label": "3-Tier <-> Leaf-Spine extranet",
        "scope": "extranet",
        "architecture": "MPLS",
        "flows": [
            {"client": "guest_pc2", "server": "dns_srv2"},
            {"client": "hq_pc1", "server": "web_srv1"},
            {"client": "admin_pc1", "server": "web_srv2"},
        ],
    },
]

PROVIDER_MPLS_INTERFACES = {
    "pe1": ["pe1-p1", "pe1-p3"],
    "pe2": ["pe2-p1", "pe2-p2"],
    "pe3": ["pe3-p2", "pe3-p4"],
    "p1": ["p1-pe1", "p1-pe2", "p1-p2", "p1-p3"],
    "p2": ["p2-pe2", "p2-pe3", "p2-p1", "p2-p4"],
    "p3": ["p3-pe1", "p3-p1", "p3-p4"],
    "p4": ["p4-pe3", "p4-p2", "p4-p3"],
}

PROVIDER_LOOPBACKS = {
    "pe1": "1.1.1.1",
    "pe2": "2.2.2.2",
    "pe3": "3.3.3.3",
}

MPLS_IP_PATH_CASES = [
    {"id": "pe1_to_pe2", "label": "PE1 -> PE2", "src": "pe1", "dst": "pe2", "dst_ip": "2.2.2.2"},
    {"id": "pe1_to_pe3", "label": "PE1 -> PE3", "src": "pe1", "dst": "pe3", "dst_ip": "3.3.3.3"},
    {"id": "pe2_to_pe3", "label": "PE2 -> PE3", "src": "pe2", "dst": "pe3", "dst_ip": "3.3.3.3"},
]

MPLS_IP_MULTIFLOW_CASE = {
    "id": "provider_core_parallel",
    "label": "Provider core concurrent flows",
    "flows": [
        {"flow_id": "pe1_to_pe2", "client": "pe1", "server": "pe2", "target": "2.2.2.2"},
        {"flow_id": "pe1_to_pe3", "client": "pe1", "server": "pe3", "target": "3.3.3.3"},
        {"flow_id": "pe2_to_pe3", "client": "pe2", "server": "pe3", "target": "3.3.3.3"},
    ],
}

MPLS_TRACE_CASES = [
    {"label": "Flat -> 3-Tier", "src": "staff_pc1", "dst": "hq_pc1"},
    {"label": "Flat -> Leaf-Spine", "src": "staff_pc1", "dst": "web_srv1"},
    {"label": "3-Tier -> Leaf-Spine", "src": "hq_pc1", "dst": "dns_srv1"},
]

MPLS_ROUTERS = [
    {"name": "pe1", "role": "PE"},
    {"name": "pe2", "role": "PE"},
    {"name": "pe3", "role": "PE"},
    {"name": "p1", "role": "P"},
    {"name": "p2", "role": "P"},
    {"name": "p3", "role": "P"},
    {"name": "p4", "role": "P"},
]

VRF_ALLOWED_CASES = [
    {"source": "staff_pc1", "target": "hq_pc1"},
    {"source": "hq_pc1", "target": "web_srv1"},
    {"source": "dns_srv1", "target": "staff_pc1"},
]

VRF_BLOCKED_IPS = {
    "staff_pc1": ["10.0.0.1", "10.100.2.1", "10.100.3.1"],
    "hq_pc1": ["10.0.0.2", "10.100.1.1", "10.100.3.1"],
    "dns_srv1": ["10.0.0.5", "10.100.1.1", "10.100.2.1"],
}

COMMAND_CACHE = {}


def _log(msg):
    print(f"[Ttool] {msg}", flush=True)


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _next_iperf_port():
    global NEXT_IPERF_PORT
    port = NEXT_IPERF_PORT
    NEXT_IPERF_PORT += 1
    if NEXT_IPERF_PORT > 65000:
        NEXT_IPERF_PORT = 5201
    return port


def _next_iperf_ports(count):
    return [_next_iperf_port() for _ in range(count)]


def _safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_mean(values):
    numeric = [_safe_float(value) for value in values]
    numeric = [value for value in numeric if value is not None]
    if not numeric:
        return None
    return float(np.mean(numeric))


def _safe_max(values):
    numeric = [_safe_float(value) for value in values]
    numeric = [value for value in numeric if value is not None]
    if not numeric:
        return 0.0
    return float(max(numeric))


def _format_metric(value, digits=2):
    numeric = _safe_float(value)
    if numeric is None:
        return "N/A"
    return f"{numeric:.{digits}f}"


def _jains_fairness(values):
    numeric = [_safe_float(value) for value in values]
    numeric = [value for value in numeric if value is not None and value >= 0.0]
    if not numeric:
        return None
    denominator = len(numeric) * sum(value * value for value in numeric)
    if denominator == 0:
        return 0.0
    return 100.0 * ((sum(numeric) ** 2) / denominator)


def _save_fig(fig, name):
    path = os.path.join(RESULT_DIR, f"{name}_{TIMESTAMP}.png")
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    _log(f"saved figure: {path}")
    return path


def _save_csv(name, fieldnames, rows):
    path = os.path.join(RESULT_DIR, f"{name}_{TIMESTAMP}.csv")
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    _log(f"saved csv: {path}")
    return path


def _save_json(name, data):
    path = os.path.join(RESULT_DIR, f"{name}_{TIMESTAMP}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    _log(f"saved json: {path}")
    return path


def _save_text(name, text):
    path = os.path.join(RESULT_DIR, f"{name}_{TIMESTAMP}.txt")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    _log(f"saved text: {path}")
    return path


def _node_map(net):
    return {host.name: host for host in net.hosts}


def _run_cmd(node, cmd, timeout=20):
    shell_cmd = f"timeout {int(timeout)} sh -lc {shlex.quote(cmd)} 2>&1"
    return node.cmd(shell_cmd)


def _command_exists(node, cmd_name):
    cache_key = (node.name, cmd_name)
    if cache_key not in COMMAND_CACHE:
        out = node.cmd(f"sh -lc 'command -v {cmd_name} >/dev/null 2>&1 && echo yes || echo no'")
        COMMAND_CACHE[cache_key] = "yes" in out
    return COMMAND_CACHE[cache_key]


def _extract_rtt_samples(output):
    samples = []
    for line in output.splitlines():
        lower = line.lower()
        if "ms" not in lower:
            continue
        if not any(token in lower for token in ["icmp_seq", "bytes from", "rtt=", "time=", "seq="]):
            continue
        match = re.search(r"(?:time|rtt)\s*[=<:]?\s*([\d.]+)\s*ms", line, flags=re.IGNORECASE)
        if match:
            samples.append(float(match.group(1)))
    return samples


def _calc_jitter_from_samples(samples):
    if samples is None or len(samples) < 2:
        return None
    deltas = [abs(samples[idx] - samples[idx - 1]) for idx in range(1, len(samples))]
    if not deltas:
        return None
    return float(np.mean(deltas))


def _ping_stats(output):
    result = {
        "sent": 0,
        "received": 0,
        "loss_pct": 100.0,
        "rtt_min": None,
        "rtt_avg": None,
        "rtt_max": None,
        "rtt_mdev": None,
        "jitter_ms": None,
        "jitter_calc_ms": None,
        "rtt_samples": [],
    }

    loss_patterns = [
        r"(?m)(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets )?received,\s*([\d.]+)%\s+packet loss",
        r"(?m)(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets )?received(?:,\s*([\d.]+)%\s+packet loss)?",
        r"(?m)(\d+)\s+packets transmitted,\s+(\d+)\s+received,\s*([\d.]+)%\s+packet loss",
    ]
    for pattern in loss_patterns:
        match = re.search(pattern, output)
        if not match:
            continue
        result["sent"] = int(match.group(1))
        result["received"] = int(match.group(2))
        if match.group(3) is not None:
            result["loss_pct"] = float(match.group(3))
        elif result["sent"]:
            result["loss_pct"] = 100.0 * (result["sent"] - result["received"]) / result["sent"]
        break

    rtt_patterns = [
        r"(?m)rtt min/avg/max/mdev = ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)\s+ms",
        r"(?m)round-trip min/avg/max(?:/(?:mdev|stddev))?\s*=\s*([\d.]+)/([\d.]+)/([\d.]+)(?:/([\d.]+))?\s*ms",
    ]
    for pattern in rtt_patterns:
        match = re.search(pattern, output)
        if not match:
            continue
        result["rtt_min"] = float(match.group(1))
        result["rtt_avg"] = float(match.group(2))
        result["rtt_max"] = float(match.group(3))
        if match.group(4) is not None:
            result["rtt_mdev"] = float(match.group(4))
        break

    samples = _extract_rtt_samples(output)
    result["rtt_samples"] = samples
    if samples:
        if result["rtt_min"] is None:
            result["rtt_min"] = float(min(samples))
        if result["rtt_avg"] is None:
            result["rtt_avg"] = float(np.mean(samples))
        if result["rtt_max"] is None:
            result["rtt_max"] = float(max(samples))
        if result["rtt_mdev"] is None and len(samples) > 1:
            result["rtt_mdev"] = float(np.std(samples))
        result["jitter_calc_ms"] = _calc_jitter_from_samples(samples)

    if result["rtt_mdev"] is not None:
        result["jitter_ms"] = result["rtt_mdev"]
    elif result["jitter_calc_ms"] is not None:
        result["jitter_ms"] = result["jitter_calc_ms"]

    return result


def _probe_path(node, dst_ip, count=10, interval=0.2, prefer_hping=False):
    use_hping = prefer_hping and _command_exists(node, "hping3")
    if use_hping:
        usec = max(1000, int(interval * 1_000_000))
        cmd = f"hping3 -q -c {count} -i u{usec} {dst_ip}"
    else:
        cmd = f"ping -c {count} -W 1 {dst_ip}"
    timeout = max(10, int(count * interval * 4) + 6)
    output = _run_cmd(node, cmd, timeout=timeout)
    return _ping_stats(output), output, "hping3" if use_hping else "ping"


def _iperf_throughput(output):
    for line in reversed(output.splitlines()):
        match = re.search(r"([\d.]+)\s+([KMG])?bits/sec", line)
        if not match:
            continue
        value = float(match.group(1))
        unit = match.group(2) or "M"
        if unit == "G":
            value *= 1000.0
        elif unit == "K":
            value /= 1000.0
        return value
    return None


def _iperf_udp_stats(output):
    patterns = [
        r"([\d.]+)\s+([KMG])?bits/sec\s+([\d.]+)\s+ms\s+(\d+)/\s*(\d+)\s+\(([\d.]+)%\)",
        r"([\d.]+)\s+([KMG])?bits/sec\s+([\d.]+)\s+ms\s+(\d+)/(\d+)\s+\(([\d.]+)%\)",
    ]
    for line in reversed(output.splitlines()):
        for pattern in patterns:
            match = re.search(pattern, line)
            if not match:
                continue
            throughput = float(match.group(1))
            unit = match.group(2) or "M"
            if unit == "G":
                throughput *= 1000.0
            elif unit == "K":
                throughput /= 1000.0
            return {
                "throughput_mbps": throughput,
                "jitter_ms": float(match.group(3)),
                "lost_datagrams": int(match.group(4)),
                "total_datagrams": int(match.group(5)),
                "loss_pct": float(match.group(6)),
            }
    return None


def _detect_iperf(node):
    if _command_exists(node, "iperf3"):
        return "iperf3"
    if _command_exists(node, "iperf"):
        return "iperf"
    return None


def _start_iperf_server(server, port):
    iperf_bin = _detect_iperf(server)
    if iperf_bin is None:
        return None
    server.cmd(f"pkill -f '{iperf_bin}.*-p {port}' 2>/dev/null || true")
    if iperf_bin == "iperf3":
        server.cmd(f"iperf3 -s -p {port} -D -1 --logfile /tmp/iperf_srv_{port}.log")
        time.sleep(1.5)
    else:
        server.cmd(f"iperf -s -p {port} -D >/tmp/iperf_srv_{port}.log 2>&1")
        time.sleep(1.5)
    return iperf_bin


def _stop_iperf_server(server, port, iperf_bin=None):
    if iperf_bin:
        server.cmd(f"pkill -f '{iperf_bin}.*-p {port}' 2>/dev/null || true")
    else:
        server.cmd("pkill -f iperf3 2>/dev/null || true")
        server.cmd("pkill -f iperf 2>/dev/null || true")


def _wait_iperf_listener(server, port, timeout_s=5):
    if not _command_exists(server, "ss"):
        return True
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        output = server.cmd(f"ss -lnt 2>/dev/null | grep -E ':{port}[[:space:]]' || true")
        if output.strip():
            return True
        time.sleep(0.2)
    return False


def _short_error(output, width=160):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return ""
    text = lines[-1]
    return text[:width]


def _resolve_mininet_cli_command(command, hosts):
    def replace_client_target(match):
        target = match.group(2)
        node = hosts.get(target)
        if node is None:
            return match.group(0)
        return f"{match.group(1)}{node.IP()}"

    return re.sub(r"(^|\s)(-c\s+)([A-Za-z0-9_.-]+)", lambda m: f"{m.group(1)}{m.group(2)}{hosts[m.group(3)].IP()}" if m.group(3) in hosts else m.group(0), command)


def _build_iperf_client_command(target, port, duration, iperf_bin, udp=False, bandwidth="10M", out_file=None):
    if iperf_bin == "iperf3":
        if udp:
            cli_command = f"timeout {duration + 15} iperf3 -u -c {target} -p {port} -b {bandwidth} -P 3 -t {duration} -f m"
        else:
            cli_command = f"timeout {duration + 15} iperf3 -c {target} -p {port} -t {duration} -P 3 -f m"
    else:
        cli_command = f"timeout {duration + 15} iperf -c {target} -p {port} -t {duration} -P 10"

    if out_file:
        return f"{cli_command} > {out_file} 2>&1 &"
    return f"{cli_command} 2>&1"


def _run_iperf_client(client, server, hosts, port, duration, iperf_bin, udp=False, bandwidth="10M", target=None):
    target = target or server.name
    cli_command = _build_iperf_client_command(target, port, duration, iperf_bin, udp=udp, bandwidth=bandwidth)

    resolved_command = _resolve_mininet_cli_command(cli_command, hosts)
    return client.cmd(resolved_command), cli_command, resolved_command


def _run_background_iperf_client(client, server, hosts, port, duration, iperf_bin, out_file, udp=False, bandwidth="10M", target=None):
    target = target or server.name
    cli_command = _build_iperf_client_command(
        target,
        port,
        duration,
        iperf_bin,
        udp=udp,
        bandwidth=bandwidth,
        out_file=out_file,
    )
    resolved_command = _resolve_mininet_cli_command(cli_command, hosts)
    client.cmd(resolved_command)
    return cli_command, resolved_command


def _measure_iperf(client, server, hosts, duration=3, attempts=3, target=None):
    last_result = None
    for attempt in range(1, attempts + 1):
        port = _next_iperf_port()
        iperf_bin = _start_iperf_server(server, port)
        if iperf_bin is None:
            return None


        server_ready = _wait_iperf_listener(server, port, timeout_s=5)
        time.sleep(0.5)
        output, cli_command, resolved_command = _run_iperf_client(
            client,
            server,
            hosts,
            port,
            duration,
            iperf_bin,
            udp=False,
            target=target,
        )
        # print("Client: ",client.name, "; Server:", server.name)
        # print(output)
        throughput = _iperf_throughput(output)
        _stop_iperf_server(server, port, iperf_bin=iperf_bin)

        last_result = {
            "throughput_mbps": throughput,
            "iperf_bin": iperf_bin,
            "raw_output": output,
            "cli_command": cli_command,
            "resolved_command": resolved_command,
            "port": port,
            "attempt": attempt,
            "server_ready": 1 if server_ready else 0,
            "error_excerpt": "" if throughput is not None and throughput > 0.0 else _short_error(output),
        }
        if throughput is not None and throughput > 0.0:
            return last_result
        time.sleep(0.6)

    return last_result


def _measure_iperf_udp_jitter(client, server, hosts, duration=3, bandwidth="10M", attempts=2, target=None):
    if _detect_iperf(client) != "iperf3" or _detect_iperf(server) != "iperf3":
        return None

    last_result = None
    for attempt in range(1, attempts + 1):
        port = _next_iperf_port()
        iperf_bin = _start_iperf_server(server, port)
        if iperf_bin != "iperf3":
            return None

        server_ready = _wait_iperf_listener(server, port, timeout_s=5)
        time.sleep(0.5)
        output, cli_command, resolved_command = _run_iperf_client(
            client,
            server,
            hosts,
            port,
            duration,
            iperf_bin,
            udp=True,
            bandwidth=bandwidth,
            target=target,
        )
        parsed = _iperf_udp_stats(output)
        _stop_iperf_server(server, port, iperf_bin=iperf_bin)

        last_result = {
            "raw_output": output,
            "cli_command": cli_command,
            "resolved_command": resolved_command,
            "port": port,
            "attempt": attempt,
            "method": "iperf3-udp",
            "throughput_mbps": None if parsed is None else parsed["throughput_mbps"],
            "jitter_ms": None if parsed is None else parsed["jitter_ms"],
            "loss_pct": None if parsed is None else parsed["loss_pct"],
            "server_ready": 1 if server_ready else 0,
            "error_excerpt": "" if parsed is not None and parsed["jitter_ms"] is not None else _short_error(output),
        }
        if parsed is not None and parsed["jitter_ms"] is not None:
            return last_result
        time.sleep(0.6)

    return last_result


def _trace_route(node, dst_ip):
    if _command_exists(node, "traceroute"):
        cmd = f"traceroute -n -w 1 -m 20 {dst_ip}"
    elif _command_exists(node, "tracepath"):
        cmd = f"tracepath -n {dst_ip}"
    else:
        return {"raw_output": "traceroute unavailable", "hops": []}

    output = _run_cmd(node, cmd, timeout=45)
    hops = []
    for line in output.splitlines():
        stripped = line.strip()
        if re.match(r"^\d+\s", stripped):
            hops.append(stripped)
    return {"raw_output": output, "hops": hops}


def _run_vtysh(node, command):
    return node.cmd(f'vtysh --vty_socket /tmp/{node.name} -c "{command}" 2>&1')


def _apply_vtysh_config(node, lines):
    if not lines:
        return ""
    joined = "\n".join(lines)
    cmd = f"""vtysh --vty_socket /tmp/{node.name} <<'VTYEOF'
enable
conf t
{joined}
end
write memory
VTYEOF
"""
    return node.cmd(cmd)


def _route_mode(route_output):
    return "MPLS labels" if "encap mpls" in route_output.lower() else "Traditional IP"


def _route_label_depth(route_output):
    match = re.search(r"encap\s+mpls\s+([^\s]+)", route_output, flags=re.IGNORECASE)
    if not match:
        return 0
    labels = [token for token in re.split(r"[/,]", match.group(1)) if token.strip()]
    return len(labels)


def _route_next_hop(route_output):
    match = re.search(r"\bvia\s+(\S+)", route_output)
    return "" if not match else match.group(1)


def _route_summary(route_output):
    summary = " ".join(line.strip() for line in route_output.splitlines() if line.strip())
    return summary[:180]


def _set_provider_mpls_state(hosts, enabled):
    state_value = 1 if enabled else 0
    command = " mpls ip" if enabled else " no mpls ip"

    for router_name, interfaces in PROVIDER_MPLS_INTERFACES.items():
        node = hosts.get(router_name)
        if node is None:
            continue

        lines = []
        for intf in interfaces:
            lines.extend([f"interface {intf}", command, "exit"])
        _apply_vtysh_config(node, lines)

        node.cmd(f"sysctl -w net.mpls.conf.all.input={state_value}")
        node.cmd(f"sysctl -w net.mpls.conf.default.input={state_value}")
        for intf in interfaces:
            node.cmd(f"sysctl -w net.mpls.conf.{intf}.input={state_value}")
            node.cmd(f"ip link set {intf} up 2>/dev/null || true")

        if not enabled:
            node.cmd("ip -f mpls route flush 2>/dev/null || true")

    time.sleep(6 if enabled else 4)


def _pair_scope(src_name, dst_name):
    left = HOST_TO_ARCH[src_name]
    right = HOST_TO_ARCH[dst_name]
    if left == right:
        return "intranet", f"{left} intranet"

    ordered = sorted([left, right], key=lambda arch: list(HOST_GROUPS.keys()).index(arch))
    return "extranet", f"{ordered[0]} <-> {ordered[1]} extranet"


def _group_color(label, architecture=None, scope=None):
    if architecture in ARCH_COLORS and architecture != "MPLS":
        return ARCH_COLORS[architecture]
    if scope == "extranet" or "extranet" in label.lower():
        return ARCH_COLORS["MPLS"]
    if "flat" in label.lower():
        return ARCH_COLORS["Flat"]
    if "3-tier" in label.lower():
        return ARCH_COLORS["3-Tier"]
    if "leaf-spine" in label.lower():
        return ARCH_COLORS["Leaf-Spine"]
    return "#546E7A"


def _table_figure(name, title, columns, rows, row_colors=None, font_size=9):
    height = max(3.5, 0.45 * (len(rows) + 2))
    width = max(10.0, 1.6 * len(columns))
    fig, ax = plt.subplots(figsize=(width, height))
    ax.axis("off")
    table = ax.table(
        cellText=rows,
        colLabels=columns,
        cellLoc="center",
        loc="center",
        bbox=[0, 0, 1, 1],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(font_size)

    for col_idx in range(len(columns)):
        table[(0, col_idx)].set_facecolor("#263238")
        table[(0, col_idx)].set_text_props(color="white", fontweight="bold")

    if row_colors is None:
        row_colors = ["#ECEFF1"] * len(rows)

    for row_idx, color in enumerate(row_colors, start=1):
        for col_idx in range(len(columns)):
            table[(row_idx, col_idx)].set_facecolor(color)

    ax.set_title(title, fontsize=12, fontweight="bold", pad=14)
    return _save_fig(fig, name)


def _find_group(group_id, groups):
    for item in groups:
        if item["id"] == group_id:
            return item
    return None


def _rows_to_map(rows, key_field):
    return {row[key_field]: row for row in rows}


def _peak_loss_map(loss_rows):
    peak = {}
    for row in loss_rows:
        current = peak.get(row["label"])
        if current is None or row["loss_pct"] > current:
            peak[row["label"]] = row["loss_pct"]
    return peak


def _render_value_labels(ax, bars, digits=2, padding_ratio=0.02):
    ymax = max(1.0, _safe_max([bar.get_height() for bar in bars]))
    for bar in bars:
        value = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            value + ymax * padding_ratio,
            f"{value:.{digits}f}",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )


def _group_candidates(group):
    candidates = group.get("candidates")
    if candidates:
        return candidates
    return [(group["client"], group["server"])]


def _group_iperf_directions(group):
    directions = ["forward"]
    if group.get("scope") == "extranet":
        directions.append("reverse")
    return directions


def _measure_group_iperf(hosts, group, duration=3):
    last_result = None
    attempts = []

    for rank, (client_name, server_name) in enumerate(_group_candidates(group), start=1):
        for direction in _group_iperf_directions(group):
            if direction == "forward":
                current_client_name, current_server_name = client_name, server_name
            else:
                current_client_name, current_server_name = server_name, client_name

            client = hosts.get(current_client_name)
            server = hosts.get(current_server_name)
            if client is None or server is None:
                continue

            reach_stats, _, reach_probe = _probe_path(client, server.IP(), count=2, interval=0.2, prefer_hping=False)
            if reach_stats["received"] == 0:
                attempts.append(
                    {
                        "candidate_rank": rank,
                        "direction": direction,
                        "client": current_client_name,
                        "server": current_server_name,
                        "reach_probe": reach_probe,
                        "reach_loss_pct": reach_stats["loss_pct"],
                        "port": "",
                        "attempt": "",
                        "iperf_bin": "unreachable",
                        "throughput_mbps": None,
                        "server_ready": "",
                        "error_excerpt": "reachability failed",
                        "cli_command": "",
                        "resolved_command": "",
                    }
                )
                continue

            result = _measure_iperf(client, server, hosts, duration=duration)
            last_result = None if result is None else {
                "candidate_rank": rank,
                "direction": direction,
                "client": current_client_name,
                "server": current_server_name,
                "reach_probe": reach_probe,
                "reach_loss_pct": reach_stats["loss_pct"],
                **result,
            }
            attempts.append(
                {
                    "candidate_rank": rank,
                    "direction": direction,
                    "client": current_client_name,
                    "server": current_server_name,
                    "reach_probe": reach_probe,
                    "reach_loss_pct": reach_stats["loss_pct"],
                    "port": "" if result is None else result["port"],
                    "attempt": "" if result is None else result["attempt"],
                    "iperf_bin": "missing" if result is None else result["iperf_bin"],
                    "throughput_mbps": None if result is None else result["throughput_mbps"],
                    "server_ready": "" if result is None else result["server_ready"],
                    "error_excerpt": "" if result is None else result["error_excerpt"],
                    "cli_command": "" if result is None else result["cli_command"],
                    "resolved_command": "" if result is None else result["resolved_command"],
                }
            )
            if result is not None and result["throughput_mbps"] is not None and result["throughput_mbps"] > 0.0:
                return last_result, attempts

    return last_result, attempts


def _measure_group_jitter(hosts, group, duration=3):
    attempts = []
    last_result = None

    for rank, (client_name, server_name) in enumerate(_group_candidates(group), start=1):
        client = hosts.get(client_name)
        server = hosts.get(server_name)
        if client is None or server is None:
            continue

        reach_stats, _, reach_probe = _probe_path(client, server.IP(), count=2, interval=0.2, prefer_hping=False)
        if reach_stats["received"] == 0:
            attempts.append(
                {
                    "candidate_rank": rank,
                    "client": client_name,
                    "server": server_name,
                    "method": "unreachable",
                    "port": "",
                    "jitter_ms": None,
                    "loss_pct": reach_stats["loss_pct"],
                    "throughput_mbps": None,
                }
            )
            continue

        udp_result = _measure_iperf_udp_jitter(client, server, hosts, duration=duration, bandwidth="10M")
        if udp_result is not None and udp_result["jitter_ms"] is not None:
            selected = {
                "candidate_rank": rank,
                "client": client_name,
                "server": server_name,
                **udp_result,
            }
            attempts.append(selected)
            return selected, attempts

        stats, _, probe = _probe_path(client, server.IP(), count=20, interval=0.2, prefer_hping=False)
        last_result = {
            "candidate_rank": rank,
            "client": client_name,
            "server": server_name,
            "method": f"{probe}-calculated",
            "port": "",
            "jitter_ms": stats["jitter_ms"],
            "loss_pct": stats["loss_pct"],
            "throughput_mbps": None,
        }
        attempts.append(last_result)
        if stats["jitter_ms"] is not None:
            return last_result, attempts

    return last_result, attempts


def _execute_concurrent_flows(hosts, flow_specs, duration=3, attempts=2):
    last_result = None

    for attempt in range(1, attempts + 1):
        active_specs = []
        failed_rows = []
        output_files = []
        active_servers = []

        for spec, port in zip(flow_specs, _next_iperf_ports(len(flow_specs))):
            client = hosts.get(spec["client"])
            server = hosts.get(spec["server"])
            target = spec.get("target") or ("" if server is None else server.IP())
            if client is None or server is None or not target:
                failed_rows.append(
                    {
                        "flow_id": spec.get("flow_id", f"{spec['client']}_to_{spec['server']}"),
                        "client": spec["client"],
                        "server": spec["server"],
                        "target": target,
                        "port": port,
                        "attempt": attempt,
                        "reach_probe": "",
                        "reach_loss_pct": None,
                        "server_ready": 0,
                        "iperf_bin": "missing-node",
                        "cli_command": "",
                        "resolved_command": "",
                        "throughput_mbps": None,
                        "error_excerpt": "missing client or server node",
                    }
                )
                continue

            reach_stats, _, reach_probe = _probe_path(client, target, count=2, interval=0.2, prefer_hping=False)
            if reach_stats["received"] == 0:
                failed_rows.append(
                    {
                        "flow_id": spec.get("flow_id", f"{spec['client']}_to_{spec['server']}"),
                        "client": spec["client"],
                        "server": spec["server"],
                        "target": target,
                        "port": port,
                        "attempt": attempt,
                        "reach_probe": reach_probe,
                        "reach_loss_pct": reach_stats["loss_pct"],
                        "server_ready": 0,
                        "iperf_bin": "unreachable",
                        "cli_command": "",
                        "resolved_command": "",
                        "throughput_mbps": None,
                        "error_excerpt": "reachability failed",
                    }
                )
                continue

            iperf_bin = _start_iperf_server(server, port)
            if iperf_bin is None:
                failed_rows.append(
                    {
                        "flow_id": spec.get("flow_id", f"{spec['client']}_to_{spec['server']}"),
                        "client": spec["client"],
                        "server": spec["server"],
                        "target": target,
                        "port": port,
                        "attempt": attempt,
                        "reach_probe": reach_probe,
                        "reach_loss_pct": reach_stats["loss_pct"],
                        "server_ready": 0,
                        "iperf_bin": "missing",
                        "cli_command": "",
                        "resolved_command": "",
                        "throughput_mbps": None,
                        "error_excerpt": "iperf unavailable",
                    }
                )
                continue

            flow_spec = {
                **spec,
                "target": target,
                "port": port,
                "reach_probe": reach_probe,
                "reach_loss_pct": reach_stats["loss_pct"],
                "iperf_bin": iperf_bin,
            }
            active_specs.append(flow_spec)
            active_servers.append((server, port, iperf_bin))

        time.sleep(1.0)

        for flow_spec in active_specs:
            client = hosts.get(flow_spec["client"])
            server = hosts.get(flow_spec["server"])
            out_file = f"/tmp/iperf_client_{flow_spec['port']}.txt"
            output_files.append((client, out_file))
            flow_spec["server_ready"] = 1 if _wait_iperf_listener(server, flow_spec["port"], timeout_s=5) else 0
            cli_command, resolved_command = _run_background_iperf_client(
                client,
                server,
                hosts,
                flow_spec["port"],
                duration,
                flow_spec["iperf_bin"],
                out_file,
                target=flow_spec["target"],
            )
            flow_spec["cli_command"] = cli_command
            flow_spec["resolved_command"] = resolved_command

        time.sleep(duration + 3)

        total = 0.0
        per_flow = []
        flow_rows = []
        for flow_spec in active_specs:
            client = hosts.get(flow_spec["client"])
            out_file = f"/tmp/iperf_client_{flow_spec['port']}.txt"
            output = client.cmd(f"cat {out_file} 2>/dev/null || true")
            throughput = _iperf_throughput(output) or 0.0
            total += throughput
            per_flow.append(throughput)
            flow_rows.append(
                {
                    "flow_id": flow_spec.get("flow_id", f"{flow_spec['client']}_to_{flow_spec['server']}"),
                    "client": flow_spec["client"],
                    "server": flow_spec["server"],
                    "target": flow_spec["target"],
                    "port": flow_spec["port"],
                    "attempt": attempt,
                    "reach_probe": flow_spec["reach_probe"],
                    "reach_loss_pct": flow_spec["reach_loss_pct"],
                    "server_ready": flow_spec["server_ready"],
                    "iperf_bin": flow_spec["iperf_bin"],
                    "cli_command": flow_spec["cli_command"],
                    "resolved_command": flow_spec["resolved_command"],
                    "throughput_mbps": throughput,
                    "error_excerpt": "" if throughput > 0.0 else _short_error(output),
                }
            )

        for client, out_file in output_files:
            client.cmd(f"rm -f {out_file} 2>/dev/null || true")

        for server, port, iperf_bin in active_servers:
            _stop_iperf_server(server, port, iperf_bin)

        last_result = {
            "aggregate_mbps": total,
            "avg_flow_mbps": _safe_mean(per_flow),
            "fairness_pct": _jains_fairness(per_flow),
            "attempt": attempt,
            "requested_flows": len(flow_specs),
            "active_flows": len(active_specs),
            "flow_rows": flow_rows,
            "failed_rows": failed_rows,
        }
        if total > 0.0:
            return last_result
        time.sleep(0.8)

    return last_result


def test_connectivity_matrix(net):
    _log("test 1 - connectivity matrix and intranet/extranet reachability")

    hosts = _node_map(net)
    host_names = []
    for arch_hosts in HOST_GROUPS.values():
        host_names.extend(arch_hosts)

    matrix = {name: {} for name in host_names}
    pair_rows = []
    aggregate = {
        label: {"sent": 0, "received": 0}
        for label in CONNECTIVITY_GROUP_ORDER
    }

    for i, src_name in enumerate(host_names):
        matrix[src_name][src_name] = 1.0
        for dst_name in host_names[i + 1 :]:
            src = hosts[src_name]
            dst = hosts[dst_name]
            stats, _, probe = _probe_path(src, dst.IP(), count=2, interval=0.2, prefer_hping=False)
            success_pct = 100.0 if stats["received"] > 0 else 0.0
            scope, group_label = _pair_scope(src_name, dst_name)
            row = {
                "src": src_name,
                "dst": dst_name,
                "scope": scope,
                "group": group_label,
                "probe": probe,
                "sent": stats["sent"],
                "received": stats["received"],
                "success_pct": success_pct,
            }
            pair_rows.append(row)
            aggregate[group_label]["sent"] += stats["sent"]
            aggregate[group_label]["received"] += stats["received"]

            matrix[src_name][dst_name] = 1.0 if success_pct > 0 else 0.0
            matrix[dst_name][src_name] = matrix[src_name][dst_name]

    aggregate_rows = []
    for group_label in CONNECTIVITY_GROUP_ORDER:
        sent = aggregate[group_label]["sent"]
        received = aggregate[group_label]["received"]
        success_pct = (100.0 * received / sent) if sent else 0.0
        scope = "intranet" if "intranet" in group_label.lower() else "extranet"
        architecture = group_label.split()[0] if scope == "intranet" else "MPLS"
        aggregate_rows.append(
            {
                "group": group_label,
                "scope": scope,
                "architecture": architecture,
                "sent": sent,
                "received": received,
                "success_pct": success_pct,
            }
        )

    _save_csv(
        "01_connectivity_pairs",
        ["src", "dst", "scope", "group", "probe", "sent", "received", "success_pct"],
        pair_rows,
    )
    _save_csv(
        "01_connectivity_summary",
        ["group", "scope", "architecture", "sent", "received", "success_pct"],
        aggregate_rows,
    )

    data = np.zeros((len(host_names), len(host_names)))
    for row_idx, src_name in enumerate(host_names):
        for col_idx, dst_name in enumerate(host_names):
            data[row_idx, col_idx] = matrix[src_name][dst_name]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(18, 7))

    cmap = matplotlib.colors.ListedColormap(["#d32f2f", "#43a047"])
    ax1.imshow(data, cmap=cmap, vmin=0.0, vmax=1.0, aspect="auto")
    ax1.set_xticks(range(len(host_names)))
    ax1.set_yticks(range(len(host_names)))
    ax1.set_xticklabels(host_names, rotation=45, ha="right", fontsize=8)
    ax1.set_yticklabels(host_names, fontsize=8)
    ax1.set_title("End-to-end reachability matrix", fontsize=11, fontweight="bold")

    for idx in range(len(HOST_GROUPS["Flat"]), len(HOST_GROUPS["Flat"]) + len(HOST_GROUPS["3-Tier"])):
        if idx == len(HOST_GROUPS["Flat"]):
            ax1.axhline(idx - 0.5, color="black", linewidth=1.5)
            ax1.axvline(idx - 0.5, color="black", linewidth=1.5)
    boundary = len(HOST_GROUPS["Flat"]) + len(HOST_GROUPS["3-Tier"])
    ax1.axhline(boundary - 0.5, color="black", linewidth=1.5)
    ax1.axvline(boundary - 0.5, color="black", linewidth=1.5)

    x = np.arange(len(aggregate_rows))
    heights = [row["success_pct"] for row in aggregate_rows]
    colors = [_group_color(row["group"], row["architecture"], row["scope"]) for row in aggregate_rows]
    bars = ax2.bar(x, heights, color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(ax2, bars, digits=1, padding_ratio=0.01)
    ax2.set_xticks(x)
    ax2.set_xticklabels([row["group"] for row in aggregate_rows], rotation=25, ha="right", fontsize=9)
    ax2.set_ylim(0, 110)
    ax2.set_ylabel("Delivery success (%)", fontsize=10)
    ax2.set_title("Intranet vs extranet connectivity success", fontsize=11, fontweight="bold")
    ax2.grid(axis="y", alpha=0.35)

    fig.suptitle("Connectivity coverage across all branches", fontsize=13, fontweight="bold")
    fig.tight_layout()
    _save_fig(fig, "01_connectivity_matrix")

    table_rows = [
        [row["group"], row["scope"], row["sent"], row["received"], f"{row['success_pct']:.1f}"]
        for row in aggregate_rows
    ]
    row_colors = [
        "#E3F2FD" if row["scope"] == "intranet" else "#F3E5F5"
        for row in aggregate_rows
    ]
    _table_figure(
        "01b_connectivity_table",
        "Connectivity summary table",
        ["Group", "Scope", "Sent", "Received", "Success %"],
        table_rows,
        row_colors=row_colors,
    )

    return {
        "pair_rows": pair_rows,
        "aggregate_rows": aggregate_rows,
    }


def test_latency_and_jitter(net):
    _log("test 2 - delay, jitter, and hop count")
    hosts = _node_map(net)
    summary_rows = []
    detail_rows = []

    for group in LATENCY_GROUPS:
        rtts = []
        jitters = []
        hops = []
        losses = []

        for src_name, dst_name in group["pairs"]:
            src = hosts.get(src_name)
            dst = hosts.get(dst_name)
            if src is None or dst is None:
                continue

            stats, _, probe = _probe_path(src, dst.IP(), count=1000, interval=0.005, prefer_hping=True)
            trace = _trace_route(src, dst.IP())
            hop_count = len(trace["hops"])

            detail_rows.append(
                {
                    "group_id": group["id"],
                    "group": group["label"],
                    "scope": group["scope"],
                    "architecture": group["architecture"],
                    "src": src_name,
                    "dst": dst_name,
                    "probe": probe,
                    "avg_rtt_ms": _safe_float(stats["rtt_avg"]),
                    "jitter_ms": _safe_float(stats["rtt_mdev"]),
                    "loss_pct": _safe_float(stats["loss_pct"]),
                    "hop_count": hop_count,
                }
            )

            if stats["rtt_avg"] is not None:
                rtts.append(stats["rtt_avg"])
            if stats["rtt_mdev"] is not None:
                jitters.append(stats["rtt_mdev"])
            losses.append(stats["loss_pct"])
            hops.append(hop_count)

        summary_rows.append(
            {
                "group_id": group["id"],
                "group": group["label"],
                "scope": group["scope"],
                "architecture": group["architecture"],
                "avg_rtt_ms": _safe_mean(rtts),
                "avg_jitter_ms": _safe_mean(jitters),
                "avg_loss_pct": _safe_mean(losses),
                "avg_hops": _safe_mean(hops),
            }
        )

    _save_csv(
        "02_latency_detail",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "src",
            "dst",
            "probe",
            "avg_rtt_ms",
            "jitter_ms",
            "loss_pct",
            "hop_count",
        ],
        detail_rows,
    )
    _save_csv(
        "02_latency_summary",
        ["group_id", "group", "scope", "architecture", "avg_rtt_ms", "avg_jitter_ms", "avg_loss_pct", "avg_hops"],
        summary_rows,
    )

    labels = [row["group"] for row in summary_rows]
    x = np.arange(len(labels))
    rtts = [row["avg_rtt_ms"] or 0.0 for row in summary_rows]
    jitters = [row["avg_jitter_ms"] or 0.0 for row in summary_rows]
    hop_counts = [row["avg_hops"] or 0.0 for row in summary_rows]
    colors = [_group_color(row["group"], row["architecture"], row["scope"]) for row in summary_rows]

    fig, axes = plt.subplots(1, 2, figsize=(20, 6))

    bars = axes[0].bar(x, rtts, color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(axes[0], bars, digits=2)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
    axes[0].set_ylabel("Average RTT (ms)")
    axes[0].set_title("Delay comparison", fontweight="bold")
    axes[0].grid(axis="y", alpha=0.35)

    # bars = axes[1].bar(x, jitters, color=colors, edgecolor="black", alpha=0.88)
    # _render_value_labels(axes[1], bars, digits=3)
    # axes[1].set_xticks(x)
    # axes[1].set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
    # axes[1].set_ylabel("Average jitter (ms)")
    # axes[1].set_title("Jitter comparison", fontweight="bold")
    # axes[1].grid(axis="y", alpha=0.35)

    bars = axes[1].bar(x, hop_counts, color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(axes[1], bars, digits=1)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
    axes[1].set_ylabel("Average hop count")
    axes[1].set_title("Path depth comparison", fontweight="bold")
    axes[1].grid(axis="y", alpha=0.35)

    fig.suptitle("Delay and stability across intranet and extranet flows", fontsize=13, fontweight="bold")
    fig.tight_layout()
    _save_fig(fig, "02_latency_jitter_hops")

    table_rows = [
        [
            row["group"],
            row["scope"],
            row["architecture"],
            _format_metric(row["avg_rtt_ms"], 3),
            # _format_metric(row["avg_jitter_ms"], 3),
            _format_metric(row["avg_loss_pct"], 2),
            _format_metric(row["avg_hops"], 1),
        ]
        for row in summary_rows
    ]
    row_colors = [
        "#E8F5E9" if row["scope"] == "intranet" else "#F3E5F5"
        for row in summary_rows
    ]
    _table_figure(
        "02b_latency_table",
        "Latency / hop summary",
        ["Group", "Scope", "Architecture", "RTT ms", "Loss %", "Hops"],
        table_rows,
        row_colors=row_colors,
    )

    return summary_rows


def test_jitter_profiles(net):
    _log("test 3 - dedicated jitter measurement with iperf3 udp or ping fallback")
    hosts = _node_map(net)
    summary_rows = []
    attempt_rows = []

    for group in THROUGHPUT_GROUPS:
        result, attempts = _measure_group_jitter(hosts, group, duration=3)
        for attempt in attempts:
            attempt_rows.append(
                {
                    "group_id": group["id"],
                    "group": group["label"],
                    "scope": group["scope"],
                    "architecture": group["architecture"],
                    "candidate_rank": attempt["candidate_rank"],
                    "client": attempt["client"],
                    "server": attempt["server"],
                    "method": attempt["method"],
                    "port": attempt["port"],
                    "jitter_ms": attempt["jitter_ms"],
                    "loss_pct": attempt["loss_pct"],
                    "throughput_mbps": attempt["throughput_mbps"],
                }
            )

        summary_rows.append(
            {
                "group_id": group["id"],
                "group": group["label"],
                "scope": group["scope"],
                "architecture": group["architecture"],
                "client": group["client"] if result is None else result["client"],
                "server": group["server"] if result is None else result["server"],
                "method": "missing" if result is None else result["method"],
                "port": "" if result is None else result["port"],
                "candidate_rank": "" if result is None else result["candidate_rank"],
                "jitter_ms": None if result is None else result["jitter_ms"],
                "loss_pct": None if result is None else result["loss_pct"],
                "throughput_mbps": None if result is None else result["throughput_mbps"],
            }
        )

    _save_csv(
        "03_jitter_summary",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "client",
            "server",
            "method",
            "port",
            "candidate_rank",
            "jitter_ms",
            "loss_pct",
            "throughput_mbps",
        ],
        summary_rows,
    )
    _save_csv(
        "03_jitter_attempts",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "candidate_rank",
            "client",
            "server",
            "method",
            "port",
            "jitter_ms",
            "loss_pct",
            "throughput_mbps",
        ],
        attempt_rows,
    )

    labels = [row["group"] for row in summary_rows]
    x = np.arange(len(labels))
    colors = [_group_color(row["group"], row["architecture"], row["scope"]) for row in summary_rows]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))
    bars = ax1.bar(x, [row["jitter_ms"] or 0.0 for row in summary_rows], color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(ax1, bars, digits=3)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=25, ha="right", fontsize=9)
    ax1.set_ylabel("Jitter (ms)")
    ax1.set_title("Jitter profile by path", fontweight="bold")
    ax1.grid(axis="y", alpha=0.35)

    bars = ax2.bar(x, [row["loss_pct"] or 0.0 for row in summary_rows], color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(ax2, bars, digits=2)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, rotation=25, ha="right", fontsize=9)
    ax2.set_ylabel("Loss (%)")
    ax2.set_title("Loss during jitter measurement", fontweight="bold")
    ax2.grid(axis="y", alpha=0.35)

    fig.suptitle("Dedicated jitter measurement", fontsize=13, fontweight="bold")
    fig.tight_layout()
    _save_fig(fig, "03_jitter_profiles")

    table_rows = [
        [
            row["group"],
            row["scope"],
            row["architecture"],
            row["method"],
            row["port"],
            row["candidate_rank"],
            _format_metric(row["jitter_ms"], 3),
            _format_metric(row["loss_pct"], 2),
        ]
        for row in summary_rows
    ]
    row_colors = [
        "#E3F2FD" if row["scope"] == "intranet" else "#F3E5F5"
        for row in summary_rows
    ]
    _table_figure(
        "03b_jitter_table",
        "Jitter summary table",
        ["Group", "Scope", "Architecture", "Method", "Port", "Candidate", "Jitter ms", "Loss %"],
        table_rows,
        row_colors=row_colors,
    )

    return summary_rows


def _measure_test4_multiflow_group(hosts, group, duration=3):
    flow_specs = [
        {
            "flow_id": f"{group['id']}_flow{idx}",
            "client": flow["client"],
            "server": flow["server"],
        }
        for idx, flow in enumerate(group["flows"], start=1)
    ]
    return _execute_concurrent_flows(hosts, flow_specs, duration=duration, attempts=2)


def test_throughput_profiles(net):
    _log("test 4 - throughput for intranet and extranet with single-flow and multi-flow views")
    hosts = _node_map(net)
    single_rows = []
    single_attempt_rows = []
    multi_rows = []
    multi_detail_rows = []

    for group in THROUGHPUT_GROUPS:
        result, attempts = _measure_group_iperf(hosts, group, duration=3)
        for attempt_row in attempts:
            single_attempt_rows.append(
                {
                    "group_id": group["id"],
                    "group": group["label"],
                    "scope": group["scope"],
                    "architecture": group["architecture"],
                    "candidate_rank": attempt_row["candidate_rank"],
                    "direction": attempt_row["direction"],
                    "client": attempt_row["client"],
                    "server": attempt_row["server"],
                    "reach_probe": attempt_row["reach_probe"],
                    "reach_loss_pct": attempt_row["reach_loss_pct"],
                    "iperf_bin": attempt_row["iperf_bin"],
                    "port": attempt_row["port"],
                    "attempt": attempt_row["attempt"],
                    "server_ready": attempt_row["server_ready"],
                    "error_excerpt": attempt_row["error_excerpt"],
                    "cli_command": attempt_row["cli_command"],
                    "resolved_command": attempt_row["resolved_command"],
                    "throughput_mbps": attempt_row["throughput_mbps"],
                }
            )

        throughput = None if result is None else result["throughput_mbps"]
        iperf_bin = "missing" if result is None else result["iperf_bin"]
        port = "" if result is None else result["port"]
        attempt = "" if result is None else result["attempt"]
        candidate_rank = "" if result is None else result["candidate_rank"]
        client_name = group["client"] if result is None else result["client"]
        server_name = group["server"] if result is None else result["server"]

        single_rows.append(
            {
                "group_id": group["id"],
                "group": group["label"],
                "scope": group["scope"],
                "architecture": group["architecture"],
                "direction": "" if result is None else result["direction"],
                "client": client_name,
                "server": server_name,
                "iperf_bin": iperf_bin,
                "port": port,
                "attempt": attempt,
                "candidate_rank": candidate_rank,
                "server_ready": "" if result is None else result["server_ready"],
                "error_excerpt": "" if result is None else result["error_excerpt"],
                "cli_command": "" if result is None else result["cli_command"],
                "resolved_command": "" if result is None else result["resolved_command"],
                "throughput_mbps": throughput,
            }
        )

    for group in TEST4_MULTIFLOW_GROUPS:
        result = _measure_test4_multiflow_group(hosts, group, duration=3)
        aggregate = None if result is None else result["aggregate_mbps"]
        avg_flow = None if result is None else result["avg_flow_mbps"]
        fairness = None if result is None else result["fairness_pct"]
        attempt = "" if result is None else result["attempt"]
        requested = len(group["flows"])
        active = 0 if result is None else result["active_flows"]

        multi_rows.append(
            {
                "group_id": group["id"],
                "group": group["label"],
                "scope": group["scope"],
                "architecture": group["architecture"],
                "requested_flows": requested,
                "active_flows": active,
                "aggregate_mbps": aggregate,
                "avg_flow_mbps": avg_flow,
                "fairness_pct": fairness,
                "attempt": attempt,
            }
        )
        if result is not None:
            for flow_row in result["flow_rows"] + result["failed_rows"]:
                multi_detail_rows.append(
                    {
                        "group_id": group["id"],
                        "group": group["label"],
                        "scope": group["scope"],
                        "architecture": group["architecture"],
                        "flow_id": flow_row["flow_id"],
                        "client": flow_row["client"],
                        "server": flow_row["server"],
                        "target": flow_row["target"],
                        "port": flow_row["port"],
                        "attempt": flow_row["attempt"],
                        "reach_probe": flow_row["reach_probe"],
                        "reach_loss_pct": flow_row["reach_loss_pct"],
                        "server_ready": flow_row["server_ready"],
                        "iperf_bin": flow_row["iperf_bin"],
                        "cli_command": flow_row["cli_command"],
                        "resolved_command": flow_row["resolved_command"],
                        "throughput_mbps": flow_row["throughput_mbps"],
                        "error_excerpt": flow_row["error_excerpt"],
                    }
                )

    _save_csv(
        "04_throughput_summary",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "direction",
            "client",
            "server",
            "iperf_bin",
            "port",
            "attempt",
            "candidate_rank",
            "server_ready",
            "error_excerpt",
            "cli_command",
            "resolved_command",
            "throughput_mbps",
        ],
        single_rows,
    )
    _save_csv(
        "04_throughput_attempts",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "candidate_rank",
            "direction",
            "client",
            "server",
            "reach_probe",
            "reach_loss_pct",
            "iperf_bin",
            "port",
            "attempt",
            "server_ready",
            "error_excerpt",
            "cli_command",
            "resolved_command",
            "throughput_mbps",
        ],
        single_attempt_rows,
    )
    _save_csv(
        "04_multiflow_summary",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "requested_flows",
            "active_flows",
            "aggregate_mbps",
            "avg_flow_mbps",
            "fairness_pct",
            "attempt",
        ],
        multi_rows,
    )
    _save_csv(
        "04_multiflow_detail",
        [
            "group_id",
            "group",
            "scope",
            "architecture",
            "flow_id",
            "client",
            "server",
            "target",
            "port",
            "attempt",
            "reach_probe",
            "reach_loss_pct",
            "server_ready",
            "iperf_bin",
            "cli_command",
            "resolved_command",
            "throughput_mbps",
            "error_excerpt",
        ],
        multi_detail_rows,
    )

    labels = [row["group"] for row in single_rows]
    single_values = [row["throughput_mbps"] or 0.0 for row in single_rows]
    multi_map = _rows_to_map(multi_rows, "group_id")
    multi_values = [multi_map.get(row["group_id"], {}).get("aggregate_mbps") or 0.0 for row in single_rows]
    colors = [_group_color(row["group"], row["architecture"], row["scope"]) for row in single_rows]

    fig, ax = plt.subplots(figsize=(14, 6))
    x = np.arange(len(labels))
    bars = ax.bar(x, single_values, color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(ax, bars, digits=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=9)
    ax.set_ylabel("Throughput (Mbps)")
    ax.set_title("Single-flow throughput comparison", fontsize=12, fontweight="bold")
    ax.grid(axis="y", alpha=0.35)
    fig.tight_layout()
    _save_fig(fig, "04_throughput_profiles")

    fig, ax = plt.subplots(figsize=(14, 6))
    bars = ax.bar(x, multi_values, color=colors, edgecolor="black", alpha=0.88)
    _render_value_labels(ax, bars, digits=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=9)
    ax.set_ylabel("Aggregate throughput (Mbps)")
    ax.set_title("Multi-flow throughput comparison", fontsize=12, fontweight="bold")
    ax.grid(axis="y", alpha=0.35)
    fig.tight_layout()
    _save_fig(fig, "04a_multiflow_throughput_profiles")

    fig, ax = plt.subplots(figsize=(15, 6))
    width = 0.38
    bars1 = ax.bar(x - width / 2.0, single_values, width, color="#42A5F5", edgecolor="black", alpha=0.9, label="Single-flow")
    bars2 = ax.bar(x + width / 2.0, multi_values, width, color="#AB47BC", edgecolor="black", alpha=0.9, label="Multi-flow aggregate")
    _render_value_labels(ax, bars1, digits=1)
    _render_value_labels(ax, bars2, digits=1)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=9)
    ax.set_ylabel("Throughput (Mbps)")
    ax.set_title("Single-flow and multi-flow throughput comparison", fontsize=12, fontweight="bold")
    ax.grid(axis="y", alpha=0.35)
    ax.legend()
    fig.tight_layout()
    _save_fig(fig, "04b_throughput_mode_comparison")

    single_table_rows = [
        [
            row["group"],
            row["scope"],
            row["architecture"],
            row["direction"],
            row["client"],
            row["server"],
            row["iperf_bin"],
            row["port"],
            row["attempt"],
            row["candidate_rank"],
            row["server_ready"],
            row["error_excerpt"],
            _format_metric(row["throughput_mbps"], 2),
        ]
        for row in single_rows
    ]
    row_colors = ["#E3F2FD" if row["scope"] == "intranet" else "#F3E5F5" for row in single_rows]
    _table_figure(
        "04c_single_flow_table",
        "Single-flow throughput table",
        ["Group", "Scope", "Architecture", "Direction", "Client", "Server", "Tool", "Port", "Attempt", "Candidate", "Ready", "Last error", "Mbps"],
        single_table_rows,
        row_colors=row_colors,
    )

    multi_table_rows = [
        [
            row["group"],
            row["scope"],
            row["architecture"],
            row["requested_flows"],
            row["active_flows"],
            _format_metric(row["aggregate_mbps"], 2),
            _format_metric(row["avg_flow_mbps"], 2),
            _format_metric(row["fairness_pct"], 2),
            row["attempt"],
        ]
        for row in multi_rows
    ]
    multi_row_colors = ["#E3F2FD" if row["scope"] == "intranet" else "#F3E5F5" for row in multi_rows]
    _table_figure(
        "04d_multiflow_table",
        "Multi-flow throughput table",
        ["Group", "Scope", "Architecture", "Requested flows", "Active flows", "Aggregate Mbps", "Avg flow Mbps", "Fairness %", "Attempt"],
        multi_table_rows,
        row_colors=multi_row_colors,
    )

    combined_table_rows = []
    for row in single_rows:
        multi_row = multi_map.get(row["group_id"], {})
        combined_table_rows.append(
            [
                row["group"],
                row["scope"],
                row["architecture"],
                _format_metric(row["throughput_mbps"], 2),
                multi_row.get("active_flows", 0),
                _format_metric(multi_row.get("aggregate_mbps"), 2),
                _format_metric(multi_row.get("avg_flow_mbps"), 2),
                _format_metric(multi_row.get("fairness_pct"), 2),
            ]
        )
    _table_figure(
        "04e_throughput_mode_table",
        "Single-flow vs multi-flow comparison table",
        ["Group", "Scope", "Architecture", "Single-flow Mbps", "Active multi-flows", "Multi-flow Mbps", "Avg flow Mbps", "Fairness %"],
        combined_table_rows,
        row_colors=row_colors,
    )

    return {
        "single_rows": single_rows,
        "single_attempt_rows": single_attempt_rows,
        "multi_rows": multi_rows,
        "multi_detail_rows": multi_detail_rows,
    }



def _run_concurrent_iperf_group(hosts, architecture, flow_count, duration=3, attempts=2):
    base_specs = [
        {
            "flow_id": f"{spec['client']}_to_{spec['server']}",
            "server": spec["server"],
            "client": spec["client"],
        }
        for spec in CONCURRENCY_FLOWS[architecture][:flow_count]
    ]
    result = _execute_concurrent_flows(hosts, base_specs, duration=duration, attempts=attempts)
    if result is None:
        return None
    return {
        "aggregate_mbps": result["aggregate_mbps"],
        "avg_flow_mbps": result["avg_flow_mbps"],
        "fairness_pct": result["fairness_pct"],
        "attempt": result["attempt"],
        "flow_rows": result["flow_rows"],
    }


def test_architecture_scaling(net):
    _log("test 5 - multi-flow scaling with intranet and extranet scenarios")
    hosts = _node_map(net)
    rows = []
    detail_rows = []

    for architecture in ["Flat", "3-Tier", "Leaf-Spine", "MPLS"]:
        for flow_count in [1, 2, 3]:
            result = _run_concurrent_iperf_group(hosts, architecture, flow_count, duration=3)
            aggregate_mbps = None if result is None else result["aggregate_mbps"]
            avg_flow_mbps = None if result is None else result["avg_flow_mbps"]
            fairness_pct = None if result is None else result["fairness_pct"]
            attempt = "" if result is None else result["attempt"]
            scope = "extranet" if architecture == "MPLS" else "intranet"
            rows.append(
                {
                    "architecture": architecture,
                    "scope": scope,
                    "flow_count": flow_count,
                    "aggregate_mbps": aggregate_mbps,
                    "avg_flow_mbps": avg_flow_mbps,
                    "fairness_pct": fairness_pct,
                    "attempt": attempt,
                }
            )
            if result is not None:
                for flow_row in result["flow_rows"]:
                    detail_rows.append(
                        {
                            "architecture": architecture,
                            "scope": scope,
                            "flow_count": flow_count,
                            "server": flow_row["server"],
                            "client": flow_row["client"],
                            "port": flow_row["port"],
                            "throughput_mbps": flow_row["throughput_mbps"],
                            "attempt": flow_row["attempt"],
                        }
                    )

    _save_csv(
        "05_multiflow_scaling",
        ["architecture", "scope", "flow_count", "aggregate_mbps", "avg_flow_mbps", "fairness_pct", "attempt"],
        rows,
    )
    _save_csv(
        "05_multiflow_detail",
        ["architecture", "scope", "flow_count", "server", "client", "port", "throughput_mbps", "attempt"],
        detail_rows,
    )

    fig, ax = plt.subplots(figsize=(11, 6))
    for architecture in ["Flat", "3-Tier", "Leaf-Spine", "MPLS"]:
        arch_rows = [row for row in rows if row["architecture"] == architecture]
        x = [row["flow_count"] for row in arch_rows]
        y = [row["aggregate_mbps"] or 0.0 for row in arch_rows]
        ax.plot(
            x,
            y,
            marker="o",
            linewidth=2.2,
            markersize=7,
            label=architecture,
            color=ARCH_COLORS.get(architecture, "#546E7A"),
        )

    ax.set_xticks([1, 2, 3])
    ax.set_xlabel("Concurrent flows")
    ax.set_ylabel("Aggregate throughput (Mbps)")
    ax.set_title("Concurrent throughput scaling per architecture", fontsize=12, fontweight="bold")
    ax.grid(alpha=0.35)
    ax.legend()
    fig.tight_layout()
    _save_fig(fig, "06_architecture_scaling")

    fig, ax = plt.subplots(figsize=(11, 6))
    fairness_rows = [row for row in rows if row["flow_count"] == 3]
    x = np.arange(len(fairness_rows))
    bars = ax.bar(
        x,
        [row["fairness_pct"] or 0.0 for row in fairness_rows],
        color=[ARCH_COLORS.get(row["architecture"], "#546E7A") for row in fairness_rows],
        edgecolor="black",
        alpha=0.88,
    )
    _render_value_labels(ax, bars, digits=1)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{row['architecture']}\n{row['scope']}" for row in fairness_rows], fontsize=9)
    ax.set_ylabel("Jain fairness (%)")
    ax.set_title("Fairness at 3 concurrent flows", fontsize=12, fontweight="bold")
    ax.set_ylim(0, 110)
    ax.grid(axis="y", alpha=0.35)
    fig.tight_layout()
    _save_fig(fig, "06b_multiflow_fairness")

    table_rows = [
        [
            row["architecture"],
            row["scope"],
            row["flow_count"],
            _format_metric(row["aggregate_mbps"], 2),
            _format_metric(row["avg_flow_mbps"], 2),
            _format_metric(row["fairness_pct"], 2),
            row["attempt"],
        ]
        for row in rows
    ]
    row_colors = []
    for row in rows:
        if row["architecture"] == "Flat":
            row_colors.append("#E3F2FD")
        elif row["architecture"] == "3-Tier":
            row_colors.append("#E8F5E9")
        elif row["architecture"] == "Leaf-Spine":
            row_colors.append("#FFF3E0")
        else:
            row_colors.append("#F3E5F5")
    _table_figure(
        "06c_architecture_scaling_table",
        "Concurrent multi-flow table",
        ["Architecture", "Scope", "Flow count", "Aggregate Mbps", "Avg flow Mbps", "Fairness %", "Attempt"],
        table_rows,
        row_colors=row_colors,
    )

    return rows




def _build_architecture_summary(latency_rows, jitter_rows, throughput_data, load_rows, scaling_rows):
    # _log("test 7 - Extranet comparison")
    latency_map = _rows_to_map(latency_rows, "group_id")
    jitter_map = _rows_to_map(jitter_rows, "group_id")
    single_map = _rows_to_map(throughput_data.get("single_rows", []), "group_id")
    multi_map = _rows_to_map(throughput_data.get("multi_rows", []), "group_id")
    peak_loss = _peak_loss_map(load_rows)
    scaling_peak = {}
    for row in scaling_rows:
        if row["flow_count"] == 3:
            scaling_peak[row["architecture"]] = row["aggregate_mbps"]

    architecture_rows = []
    for group_id in ["flat_intranet", "tier3_intranet", "leaf_intranet"]:
        latency = latency_map.get(group_id, {})
        single = single_map.get(group_id, {})
        multi = multi_map.get(group_id, {})
        architecture = latency.get("architecture", single.get("architecture", ""))
        architecture_rows.append(
            {
                "model": architecture,
                "avg_rtt_ms": latency.get("avg_rtt_ms"),
                "avg_jitter_ms": jitter_map.get(group_id, {}).get("jitter_ms", latency.get("avg_jitter_ms")),
                "avg_hops": latency.get("avg_hops"),
                "single_flow_mbps": single.get("throughput_mbps"),
                "test4_multi_flow_mbps": multi.get("aggregate_mbps"),
                "peak_loss_pct": jitter_map.get(group_id, {}).get("loss_pct"),
                "aggregate_3flow_mbps": scaling_peak.get(architecture),
            }
        )


    extranet_rows = []
    for group_id in ["flat_tier_extranet", "flat_leaf_extranet", "tier_leaf_extranet"]:
        latency = latency_map.get(group_id, {})
        single = single_map.get(group_id, {})
        multi = multi_map.get(group_id, {})
        extranet_rows.append(
            {
                "path": latency.get("group", single.get("group", group_id)),
                "avg_rtt_ms": latency.get("avg_rtt_ms"),
                "avg_jitter_ms": jitter_map.get(group_id, {}).get("jitter_ms", latency.get("avg_jitter_ms")),
                "avg_hops": latency.get("avg_hops"),
                "single_flow_mbps": single.get("throughput_mbps"),
                "multi_flow_mbps": multi.get("aggregate_mbps"),
                "peak_loss_pct": jitter_map.get(group_id, {}).get("loss_pct"),
                "aggregate_3flow_mbps": scaling_peak.get("MPLS"),
            }
        )
    return {
        "architecture_rows": architecture_rows,
        "extranet_rows": extranet_rows,
    }



def test_complete_summary(connectivity_data, latency_rows, throughput_rows, load_rows, scaling_rows, mpls_data, vrf_data, comparison_data):
    _log("test 6 - final summary (table only)")

    architecture_rows = comparison_data["architecture_rows"]
    extranet_rows = comparison_data["extranet_rows"]

    fig, ax = plt.subplots(figsize=(14, 6))
    fig.patch.set_facecolor("#FAFAFA")
    ax.axis("off")

    dashboard_rows = []

    for row in architecture_rows:
        dashboard_rows.append([
            "Architecture",
            row["model"],
            _format_metric(row["avg_rtt_ms"], 3),
            _format_metric(row["avg_jitter_ms"], 3),
            _format_metric(row["single_flow_mbps"], 2),
            _format_metric(row["aggregate_3flow_mbps"], 2),
            _format_metric(row["peak_loss_pct"], 2),
        ])

    for row in extranet_rows:
        dashboard_rows.append([
            "Extranet",
            row["path"],
            _format_metric(row["avg_rtt_ms"], 3),
            _format_metric(row["avg_jitter_ms"], 3),
            _format_metric(row["single_flow_mbps"], 2),
            _format_metric(row["multi_flow_mbps"], 2),
            _format_metric(row["peak_loss_pct"], 2),
        ])

    table = ax.table(
        cellText=dashboard_rows,
        colLabels=["Type", "Name", "RTT ms", "Jitter ms", "Single-flow Mbps", "Multi-flow Mbps", "Packet loss %"],
        cellLoc="center",
        loc="center",
        bbox=[0, 0, 1, 1],
    )

    table.auto_set_font_size(False)
    table.set_fontsize(9)

    for col_idx in range(7):
        table[(0, col_idx)].set_facecolor("#263238")
        table[(0, col_idx)].set_text_props(color="white", fontweight="bold")

    for row_idx in range(1, len(dashboard_rows) + 1):
        fill = "#E3F2FD" if dashboard_rows[row_idx - 1][0] == "Architecture" else "#F3E5F5"
        for col_idx in range(7):
            table[(row_idx, col_idx)].set_facecolor(fill)

    ax.set_title("Model comparison dashboard", fontsize=13, fontweight="bold", pad=12)

    fig.suptitle("Performance dashboard", fontsize=15, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    _save_fig(fig, "06_dashboard")

    _save_json(
        "06_dashboard_data",
        {
            "connectivity": connectivity_data,
            "latency": latency_rows,
            "throughput": throughput_rows,
            "load": load_rows,
            "scaling": scaling_rows,
            "mpls": mpls_data,
            "vrf": vrf_data,
            "comparison": comparison_data,
        },
    )


def _load_topo4_setup_functions():
    try:
        from topo4 import ip_routing_setup, mpls_setup
    except Exception as exc:
        raise RuntimeError(f"cannot import ip_routing_setup/mpls_setup from topo4.py: {exc}") from exc
    return {
        "ip_routing": ip_routing_setup,
        "mpls": mpls_setup,
    }


def _wait_after_setup(label, seconds=SETUP_CONVERGENCE_WAIT):
    _log(f"waiting {seconds} seconds for {label} convergence")
    waited = 0
    while waited < seconds:
        chunk = min(30, seconds - waited)
        time.sleep(chunk)
        waited += chunk
        if waited < seconds:
            _log(f"{label} convergence wait: {waited}/{seconds}s")
    _log(f"{label} convergence wait complete")


def _apply_topo4_setup(net, setup_func, label):
    _log(f"applying topo4 setup: {label}")
    setup_func(net)
    _wait_after_setup(label)


def _short_hop_summary(hops, limit=5):
    if not hops:
        return ""
    if len(hops) <= limit:
        return " | ".join(hops)
    return " | ".join(hops[:limit] + [f"... {len(hops)} hops"])


def _mpls_table_entry_count(output):
    entries = 0
    ignored_tokens = [
        "error",
        "not supported",
        "cannot",
        "invalid",
        "rtnetlink",
        "no such",
        "operation not permitted",
    ]
    for line in output.splitlines():
        text = line.strip()
        lower = text.lower()
        if not text or any(token in lower for token in ignored_tokens):
            continue
        if re.match(r"^\d+", text) or " dev " in lower or " via " in lower:
            entries += 1
    return entries


def _collect_provider_route_evidence(hosts, mode_id, mode_label):
    rows = []
    for case in MPLS_IP_PATH_CASES:
        src = hosts.get(case["src"])
        if src is None:
            rows.append(
                {
                    "mode_id": mode_id,
                    "mode": mode_label,
                    "path_id": case["id"],
                    "path": case["label"],
                    "src": case["src"],
                    "dst": case["dst"],
                    "dst_ip": case["dst_ip"],
                    "route_mode": "missing-node",
                    "label_depth": 0,
                    "mpls_table_entries": 0,
                    "next_hop": "",
                    "route_summary": "missing source node",
                }
            )
            continue

        route_output = _run_cmd(src, f"ip route get {case['dst_ip']}", timeout=15)
        mpls_output = _run_cmd(src, "ip -f mpls route show", timeout=15)
        label_depth = _route_label_depth(route_output)
        mpls_table_entries = _mpls_table_entry_count(mpls_output)
        route_mode = "MPLS labels" if label_depth > 0 or mpls_table_entries > 0 else "Traditional IP"

        rows.append(
            {
                "mode_id": mode_id,
                "mode": mode_label,
                "path_id": case["id"],
                "path": case["label"],
                "src": case["src"],
                "dst": case["dst"],
                "dst_ip": case["dst_ip"],
                "route_mode": route_mode,
                "label_depth": label_depth,
                "mpls_table_entries": mpls_table_entries,
                "next_hop": _route_next_hop(route_output),
                "route_summary": _route_summary(route_output),
            }
        )
    return rows


def _measure_mpls_ip_path_rows(hosts, mode_id, mode_label):
    rows = []
    for case in MPLS_TRACE_CASES:
        src_name = case["src"]
        dst_name = case["dst"]
        src = hosts.get(src_name)
        dst = hosts.get(dst_name)
        path_id = _slug(case["label"])

        if src is None or dst is None:
            rows.append(
                {
                    "mode_id": mode_id,
                    "mode": mode_label,
                    "path_id": path_id,
                    "path": case["label"],
                    "client": src_name,
                    "server": dst_name,
                    "server_ip": "",
                    "probe": "missing-node",
                    "sent": 0,
                    "received": 0,
                    "loss_pct": None,
                    "avg_rtt_ms": None,
                    "jitter_ms": None,
                    "hop_count": None,
                    "throughput_mbps": None,
                    "iperf_bin": "missing-node",
                    "iperf_attempt": "",
                    "trace_summary": "",
                    "error_excerpt": "missing source or destination node",
                }
            )
            continue

        stats, _, probe = _probe_path(src, dst.IP(), count=50, interval=1, prefer_hping=False)
        trace = _trace_route(src, dst.IP())
        iperf_result = None
        if stats["received"] > 0:
            iperf_result = _measure_iperf(src, dst, hosts, duration=3, attempts=2)

        rows.append(
            {
                "mode_id": mode_id,
                "mode": mode_label,
                "path_id": path_id,
                "path": case["label"],
                "client": src_name,
                "server": dst_name,
                "server_ip": dst.IP(),
                "probe": probe,
                "sent": stats["sent"],
                "received": stats["received"],
                "loss_pct": _safe_float(stats["loss_pct"]),
                "avg_rtt_ms": _safe_float(stats["rtt_avg"]),
                "jitter_ms": _safe_float(stats["jitter_ms"]),
                "hop_count": len(trace["hops"]),
                "throughput_mbps": None if iperf_result is None else iperf_result["throughput_mbps"],
                "iperf_bin": "skipped-unreachable" if iperf_result is None else iperf_result["iperf_bin"],
                "iperf_attempt": "" if iperf_result is None else iperf_result["attempt"],
                "trace_summary": _short_hop_summary(trace["hops"]),
                "error_excerpt": "" if iperf_result is None else iperf_result["error_excerpt"],
            }
        )
    return rows


def _measure_mpls_ip_multiflow(hosts, mode_id, mode_label):
    flow_specs = [
        {
            "flow_id": f"extranet_flow{idx}_{spec['client']}_to_{spec['server']}",
            "client": spec["client"],
            "server": spec["server"],
        }
        for idx, spec in enumerate(CONCURRENCY_FLOWS["MPLS"], start=1)
    ]
    result = _execute_concurrent_flows(hosts, flow_specs, duration=4, attempts=2)
    if result is None:
        return (
            {
                "mode_id": mode_id,
                "mode": mode_label,
                "requested_flows": len(flow_specs),
                "active_flows": 0,
                "aggregate_mbps": None,
                "avg_flow_mbps": None,
                "fairness_pct": None,
                "attempt": "",
            },
            [],
        )

    summary_row = {
        "mode_id": mode_id,
        "mode": mode_label,
        "requested_flows": result["requested_flows"],
        "active_flows": result["active_flows"],
        "aggregate_mbps": result["aggregate_mbps"],
        "avg_flow_mbps": result["avg_flow_mbps"],
        "fairness_pct": result["fairness_pct"],
        "attempt": result["attempt"],
    }
    detail_rows = []
    for row in result["flow_rows"] + result["failed_rows"]:
        detail_rows.append({"mode_id": mode_id, "mode": mode_label, **row})
    return summary_row, detail_rows


def _build_mpls_ip_overall_rows(path_rows, route_rows, multi_summary_rows):
    overall_rows = []
    for mode_id, mode_label in [("mpls", "MPLS/L3VPN"), ("ip_routing", "Traditional IP Routing")]:
        current_paths = [row for row in path_rows if row["mode_id"] == mode_id]
        current_routes = [row for row in route_rows if row["mode_id"] == mode_id]
        current_multi = next((row for row in multi_summary_rows if row["mode_id"] == mode_id), {})
        label_switched_paths = sum(
            1
            for row in current_routes
            if int(row.get("label_depth") or 0) > 0 or int(row.get("mpls_table_entries") or 0) > 0
        )

        overall_rows.append(
            {
                "mode_id": mode_id,
                "mode": mode_label,
                "avg_rtt_ms": _safe_mean([row["avg_rtt_ms"] for row in current_paths]),
                "avg_jitter_ms": _safe_mean([row["jitter_ms"] for row in current_paths]),
                "avg_loss_pct": _safe_mean([row["loss_pct"] for row in current_paths]),
                "avg_hops": _safe_mean([row["hop_count"] for row in current_paths]),
                "avg_single_flow_mbps": _safe_mean([row["throughput_mbps"] for row in current_paths]),
                "aggregate_3flow_mbps": current_multi.get("aggregate_mbps"),
                "avg_3flow_mbps": current_multi.get("avg_flow_mbps"),
                "fairness_pct": current_multi.get("fairness_pct"),
                "label_switched_paths": label_switched_paths,
                "avg_label_depth": _safe_mean([row["label_depth"] for row in current_routes]),
                "route_mode": "MPLS labels" if label_switched_paths > 0 else "Traditional IP",
            }
        )
    return overall_rows


def _save_mpls_ip_figures(overall_rows, path_rows, route_rows):
    modes = [row["mode"] for row in overall_rows]
    colors = ["#8E44AD" if row["mode_id"] == "mpls" else "#546E7A" for row in overall_rows]
    x = np.arange(len(modes))

    metric_specs = [
        ("avg_rtt_ms", "Average RTT (ms)", 3),
        ("avg_jitter_ms", "Average jitter (ms)", 3),
        ("avg_loss_pct", "Packet loss (%)", 2),
        ("avg_single_flow_mbps", "Single-flow throughput (Mbps)", 2),
        ("aggregate_3flow_mbps", "3-flow aggregate throughput (Mbps)", 2),
        ("label_switched_paths", "Label-switched route evidence", 0),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(18, 9))
    for ax, (field, title, digits) in zip(axes.flatten(), metric_specs):
        values = [row[field] or 0.0 for row in overall_rows]
        bars = ax.bar(x, values, color=colors, edgecolor="black", alpha=0.9)
        _render_value_labels(ax, bars, digits=digits)
        ax.set_xticks(x)
        ax.set_xticklabels(modes, rotation=15, ha="right", fontsize=9)
        ax.set_title(title, fontweight="bold")
        ax.grid(axis="y", alpha=0.35)

    fig.suptitle("MPLS/L3VPN vs traditional IP routing", fontsize=14, fontweight="bold")
    fig.tight_layout()
    _save_fig(fig, "09_mpls_vs_ip_comparison")

    table_rows = [
        [
            row["mode"],
            _format_metric(row["avg_rtt_ms"], 3),
            _format_metric(row["avg_jitter_ms"], 3),
            _format_metric(row["avg_loss_pct"], 2),
            _format_metric(row["avg_hops"], 1),
            _format_metric(row["avg_single_flow_mbps"], 2),
            _format_metric(row["aggregate_3flow_mbps"], 2),
            _format_metric(row["fairness_pct"], 2),
            str(row["label_switched_paths"]),
            _format_metric(row["avg_label_depth"], 1),
        ]
        for row in overall_rows
    ]
    _table_figure(
        "09b_mpls_vs_ip_table",
        "MPLS vs traditional IP routing data table",
        ["Mode", "RTT ms", "Jitter ms", "Loss %", "Hops", "1-flow Mbps", "3-flow Mbps", "Fairness %", "Label paths", "Label depth"],
        table_rows,
        row_colors=["#F3E5F5" if row["mode_id"] == "mpls" else "#ECEFF1" for row in overall_rows],
        font_size=8,
    )

    path_table_rows = [
        [
            row["mode"],
            row["path"],
            _format_metric(row["avg_rtt_ms"], 3),
            _format_metric(row["jitter_ms"], 3),
            _format_metric(row["loss_pct"], 2),
            _format_metric(row["hop_count"], 0),
            _format_metric(row["throughput_mbps"], 2),
            row["probe"],
        ]
        for row in path_rows
    ]
    _table_figure(
        "09c_mpls_vs_ip_path_table",
        "Per-path MPLS/IP routing measurements",
        ["Mode", "Path", "RTT ms", "Jitter ms", "Loss %", "Hops", "Mbps", "Probe"],
        path_table_rows,
        row_colors=["#F3E5F5" if row["mode_id"] == "mpls" else "#ECEFF1" for row in path_rows],
        font_size=8,
    )

    route_table_rows = [
        [
            row["mode"],
            row["path"],
            row["route_mode"],
            row["label_depth"],
            row["mpls_table_entries"],
            row["next_hop"],
        ]
        for row in route_rows
    ]
    _table_figure(
        "09d_mpls_route_evidence_table",
        "Provider route evidence",
        ["Mode", "PE path", "Route mode", "Label depth", "MPLS entries", "Next hop"],
        route_table_rows,
        row_colors=["#F3E5F5" if row["mode_id"] == "mpls" else "#ECEFF1" for row in route_rows],
        font_size=8,
    )


def test_mpls_vs_ip_routing(net):
    _log("test 7 - MPLS/L3VPN operation compared with traditional IP routing")
    setup_functions = _load_topo4_setup_functions()
    hosts = _node_map(net)

    path_rows = []
    route_rows = []
    multi_summary_rows = []
    multi_detail_rows = []

    mode_plan = [
        ("ip_routing", "Traditional IP Routing", setup_functions["ip_routing"]),
        ("mpls", "MPLS/L3VPN", setup_functions["mpls"]),
    ]

    last_mode_id = None
    try:
        for mode_id, mode_label, setup_func in mode_plan:
            _apply_topo4_setup(net, setup_func, mode_label)
            last_mode_id = mode_id

            _log(f"collecting provider route evidence for {mode_label}")
            route_rows.extend(_collect_provider_route_evidence(hosts, mode_id, mode_label))

            _log(f"measuring end-to-end extranet paths for {mode_label}")
            path_rows.extend(_measure_mpls_ip_path_rows(hosts, mode_id, mode_label))

            _log(f"measuring 3 concurrent extranet flows for {mode_label}")
            summary_row, detail_rows = _measure_mpls_ip_multiflow(hosts, mode_id, mode_label)
            multi_summary_rows.append(summary_row)
            multi_detail_rows.extend(detail_rows)
    finally:
        if last_mode_id != "mpls":
            try:
                _apply_topo4_setup(net, setup_functions["mpls"], "MPLS/L3VPN restore")
            except Exception as exc:
                _log(f"warning: could not restore MPLS/L3VPN after test 7: {exc}")

    overall_rows = _build_mpls_ip_overall_rows(path_rows, route_rows, multi_summary_rows)

    _save_csv(
        "07_mpls_vs_ip_overall",
        [
            "mode_id",
            "mode",
            "avg_rtt_ms",
            "avg_jitter_ms",
            "avg_loss_pct",
            "avg_hops",
            "avg_single_flow_mbps",
            "aggregate_3flow_mbps",
            "avg_3flow_mbps",
            "fairness_pct",
            "label_switched_paths",
            "avg_label_depth",
            "route_mode",
        ],
        overall_rows,
    )
    _save_csv(
        "07_mpls_vs_ip_paths",
        [
            "mode_id",
            "mode",
            "path_id",
            "path",
            "client",
            "server",
            "server_ip",
            "probe",
            "sent",
            "received",
            "loss_pct",
            "avg_rtt_ms",
            "jitter_ms",
            "hop_count",
            "throughput_mbps",
            "iperf_bin",
            "iperf_attempt",
            "trace_summary",
            "error_excerpt",
        ],
        path_rows,
    )
    _save_csv(
        "07_mpls_vs_ip_routes",
        [
            "mode_id",
            "mode",
            "path_id",
            "path",
            "src",
            "dst",
            "dst_ip",
            "route_mode",
            "label_depth",
            "mpls_table_entries",
            "next_hop",
            "route_summary",
        ],
        route_rows,
    )
    _save_csv(
        "07_mpls_vs_ip_multiflow",
        [
            "mode_id",
            "mode",
            "requested_flows",
            "active_flows",
            "aggregate_mbps",
            "avg_flow_mbps",
            "fairness_pct",
            "attempt",
        ],
        multi_summary_rows,
    )
    _save_csv(
        "07_mpls_vs_ip_multiflow_detail",
        [
            "mode_id",
            "mode",
            "flow_id",
            "client",
            "server",
            "target",
            "port",
            "attempt",
            "reach_probe",
            "reach_loss_pct",
            "server_ready",
            "iperf_bin",
            "cli_command",
            "resolved_command",
            "throughput_mbps",
            "error_excerpt",
        ],
        multi_detail_rows,
    )

    _save_mpls_ip_figures(overall_rows, path_rows, route_rows)
    _save_json(
        "07_mpls_vs_ip_data",
        {
            "overall_rows": overall_rows,
            "path_rows": path_rows,
            "route_rows": route_rows,
            "multi_summary_rows": multi_summary_rows,
            "multi_detail_rows": multi_detail_rows,
            "setup_convergence_wait_seconds": SETUP_CONVERGENCE_WAIT,
        },
    )

    return {
        "overall_rows": overall_rows,
        "path_rows": path_rows,
        "route_rows": route_rows,
        "multi_summary_rows": multi_summary_rows,
        "multi_detail_rows": multi_detail_rows,
    }


def run_all_tests(net):
    _log("starting full test suite for topo4.py")
    _log(f"results directory: {os.path.abspath(RESULT_DIR)}")
    _log(f"timestamp: {TIMESTAMP}")
    _log("waiting 40 seconds for routing, MPLS, and BGP convergence")
    time.sleep(40)

    connectivity_data = {"pair_rows": [], "aggregate_rows": []}
    latency_rows = []
    jitter_rows = []
    throughput_data = {
        "single_rows": [],
        "single_attempt_rows": [],
        "multi_rows": [],
        "multi_detail_rows": [],
    }
    load_rows = []
    scaling_rows = []
    mpls_data = {"path_rows": [], "router_rows": []}
    vrf_data = {"detail_rows": [], "summary_rows": []}
    mpls_ip_data = {
        "overall_rows": [],
        "path_rows": [],
        "route_rows": [],
        "multi_summary_rows": [],
        "multi_detail_rows": [],
    }
    summary_data = {"comparison": {"architecture_rows": [], "extranet_rows": []}, "provider_mode_rows": [], "overall_rows": []}

    try:
        connectivity_data = test_connectivity_matrix(net)
    except Exception as exc:
        _log(f"warning: connectivity test failed: {exc}")

    try:
        latency_rows = test_latency_and_jitter(net)
    except Exception as exc:
        _log(f"warning: latency test failed: {exc}")

    try:
        jitter_rows = test_jitter_profiles(net)
    except Exception as exc:
        _log(f"warning: jitter test failed: {exc}")

    try:
        throughput_data = test_throughput_profiles(net)
    except Exception as exc:
        _log(f"warning: throughput test failed: {exc}")


    try:
        scaling_rows = test_architecture_scaling(net)
    except Exception as exc:
        _log(f"warning: scaling test failed: {exc}")

    try:
        comparison_data = _build_architecture_summary(
            latency_rows,
            jitter_rows,
            throughput_data,
            load_rows,
            scaling_rows
        )
        summary_data = test_complete_summary(
            connectivity_data,
            latency_rows,
            throughput_data,   # đúng vị trí
            load_rows,
            scaling_rows,
            mpls_data,
            vrf_data,
            comparison_data    # thay cho mpls_ip_data
        )
    except Exception as exc:
        _log(f"warning: final summary failed: {exc}")

    try:
        mpls_ip_data = test_mpls_vs_ip_routing(net)
    except Exception as exc:
        _log(f"warning: MPLS vs IP routing test failed: {exc}")

    _log("all tests complete")
    return {
        "connectivity": connectivity_data,
        "latency": latency_rows,
        "jitter": jitter_rows,
        "throughput": throughput_data,
        "load": load_rows,
        "scaling": scaling_rows,
        "mpls": mpls_data,
        "vrf": vrf_data,
        "mpls_vs_ip": mpls_ip_data,
        "summary": summary_data,
    }


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from mininet.log import setLogLevel
        from topology import build_topology

        setLogLevel("warning")
        os.system("sudo bash -c \'for i in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $i; done\'")
        network = build_topology()
        try:
            
            run_all_tests(network)
        finally:
            network.stop()
    except ImportError as exc:
        print(f"[ERROR] Import failed: {exc}")
        print("Make sure topo4.py is in the same directory as too3.py")
        sys.exit(1)
