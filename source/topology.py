#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from mininet.net import Mininet
from mininet.node import Node, OVSSwitch
from mininet.link import TCLink
from mininet.log import setLogLevel, info
from mininet.cli import CLI
from mininet.node import Host
import time
from test import test_connectivity_matrix,  test_jitter_profiles, run_all_tests, test_mpls_vs_ip_routing, test_latency_and_jitter, test_throughput_profiles, test_architecture_scaling
import os

class CustomCLI(CLI):
    def do_test(self, line):
        """
        Gõ:
            test pingall
        """
        args = line.strip().split()
        
        if len(args) != 0 and args[0] == "case":

            if len(args) < 2: 
                print("test case 1: Kiểm tra ping kết nối đến các Hosts\n")
                print("test case 2: Kiểm tra Delay (RTT)\n")
                print("test case 3: Kiểm tra Jitter và Packet Loss khi tăng tải\n")
                print("test case 4: Kiểm tra Throughput\n")
                print("test case 5: Kiểm tra khả năng Scaling\n")
                print("test case 6: So sánh tổng quát hiệu năng giữa IP routing và MPLS (Label Switching)\n")
                return

            if args[1] == "1":
                test_connectivity_matrix(self.mn)
                return
            
            if args[1] == "2":
                test_latency_and_jitter(self.mn)
                return

            if args[1] == "3":
                test_jitter_profiles(self.mn)
                return
            
            if args[1] == "4":
                test_throughput_profiles(self.mn)
                return
            
            if args[1] == "5":
                test_architecture_scaling(self.mn)
                return
            
            if args[1] == "6":
                test_mpls_vs_ip_routing(self.mn)
                return



        if len(args) != 0 and args[0] == "all":
            run_all_tests(self.mn)
            return

        if len(args) == 0 or args[0] != "pingall":
            print("Usage: \nPing: test pingall\n ")
            print("MPLS: mpls_setup\n ")
            print("IP Routing: ip_routing_setup\n ")
            print("Test case x: x=1->6\n ")
            return

        # Chỉ lấy thiết bị đầu cuối: PC/SRV.
        # LinuxRouter của bạn kế thừa Node, không phải Host, nên sẽ bị loại.
        end_hosts = [h for h in self.mn.hosts if isinstance(h, Host)]

        if len(end_hosts) < 2:
            print("Not enough end hosts to test.")
            return

        total_pairs = 0
        passed_pairs = 0
        failed_pairs = []

        for i in range(len(end_hosts)):
            for j in range(i + 1, len(end_hosts)):
                h1 = end_hosts[i]
                h2 = end_hosts[j]
                total_pairs += 1

                # Ping 1 gói. Dùng IP để chắc chắn nhất.
                out = h1.cmd(f'ping -c 1 -W 1 {h2.IP()}')

                # Chỉ tính nếu KHÔNG có "100% packet loss"
                if "100% packet loss" not in out:
                    passed_pairs += 1
                else:
                    failed_pairs.append(f"{h1.name} -> {h2.name}")

        print("\n========== TEST PINGALL ==========")
        print(f"End hosts        : {len(end_hosts)}")
        print(f"Total pairs      : {total_pairs}")
        print(f"Passed pairs     : {passed_pairs}")
        print(f"Failed pairs     : {len(failed_pairs)}")

        if failed_pairs:
            print("Failed detail:")
            for item in failed_pairs:
                print(f"  - {item}")
        print("=================================\n")

    def help_test(self):
        print("test pingall: ping giữa tất cả end-hosts (PC/SRV), bỏ qua router/switch")

    def do_mpls_setup(self, line):
        """Chuyển extranet về MPLS/L3VPN."""
        mpls_setup(self.mn)

    def help_mpls_setup(self):
        print("mpls_setup: flush IP-routing extranet rồi cấu hình lại MPLS/L3VPN")

    def do_ip_routing_setup(self, line):
        """Chuyển extranet sang định tuyến IP thuần OSPF."""
        ip_routing_setup(self.mn)

    def help_ip_routing_setup(self):
        print("ip_routing_setup: flush MPLS/BGP/VRF extranet rồi chạy OSPF thường")

def _apply_frr(node, lines):
    """
    Gửi cấu hình FRR qua vtysh.
    Node phải đã start zebra/ospfd.
    """
    conf_dir = f"/tmp/{node.name}"
    cmds = "\n".join(lines) + "\n"
    node.cmd(f"""vtysh --vty_socket {conf_dir} <<'VTYEOF'
enable
conf t
{cmds}end
write memory
VTYEOF
""")
    
def config_ospf_via_vtysh(node, router_id, networks, extra_lines=None):
    """
    networks: list[tuple[str, str]]
        ví dụ [("10.20.0.0/30", "0"), ("192.168.10.0/24", "0")]
    extra_lines: list[str]
    """
    lines = [
        "router ospf",
        f" ospf router-id {router_id}",
        " passive-interface lo",
    ]
    for net, area in networks:
        lines.append(f" network {net} area {area}")
    lines.append("exit")
    if extra_lines:
        lines.extend(extra_lines)
    _apply_frr(node, lines)


def configure_access_vlan(switch, vlan_id, host_ports, uplink_port):
    """
    host_ports: các port nối PC
    uplink_port: port trunk nối lên dist router
    """
    for p in host_ports:
        switch.cmd(f'ovs-vsctl set port {switch.name}-eth{p} tag={vlan_id}')
    switch.cmd(f'ovs-vsctl set port {switch.name}-eth{uplink_port} trunks={vlan_id}')




def configure_router_vlan_interface(router, parent_if, vlan_id, ip_cidr):
    subif = f"{parent_if}.{vlan_id}"
    router.cmd(f'ip link set dev {parent_if} up')
    router.cmd(f'ip link del {subif} 2>/dev/null || true')
    router.cmd(f'ip link add link {parent_if} name {subif} type vlan id {vlan_id}')
    router.cmd(f'ip addr flush dev {parent_if}')
    router.cmd(f'ip addr add {ip_cidr} dev {subif}')
    router.cmd(f'ip link set dev {subif} up')
    return subif

# ============================================================
# PART 3: CHI NHÁNH 3 - SPINE / LEAF + VXLAN
# ============================================================

def configure_access_vlan(switch, access_vlan, host_ports, uplink_port):
    for p in host_ports:
        switch.cmd(f'ovs-vsctl set port {switch.name}-eth{p} tag={access_vlan}')
    switch.cmd(f'ovs-vsctl set port {switch.name}-eth{uplink_port} trunks={access_vlan}')


def _add_vlan_bridge_with_vxlan(leaf, trunk_if, vlan_id, vni, vtep_ip, remote_vteps, gw_ip):
    """
    trunk_if   : cổng nối xuống access switch, ví dụ leaf1-eth0
    vlan_id    : 50 / 51 / 52
    vni        : 5050 / 5151 / 5252
    vtep_ip    : loopback dùng cho VXLAN
    remote_vteps: list IP loopback của leaf đối tác
    gw_ip      : gateway IP gán trên bridge
    """
    subif = f"{trunk_if}.{vlan_id}"
    br = f"br{vlan_id}"
    vx = f"vxlan{vlan_id}"

    leaf.cmd(f'ip link set {trunk_if} up')
    leaf.cmd(f'ip link del {subif} 2>/dev/null || true')
    leaf.cmd(f'ip link add link {trunk_if} name {subif} type vlan id {vlan_id}')
    leaf.cmd(f'ip link set {subif} up')

    leaf.cmd(f'ip link del {br} 2>/dev/null || true')
    leaf.cmd(f'ip link add {br} type bridge')
    leaf.cmd(f'ip link set {br} type bridge stp_state 0')
    leaf.cmd(f'ip link set {br} up')
    leaf.cmd(f'ip link set {subif} master {br}')

    leaf.cmd(f'ip link del {vx} 2>/dev/null || true')
    leaf.cmd(
        f'ip link add {vx} type vxlan id {vni} '
        f'local {vtep_ip} dstport 4789 nolearning'
    )
    leaf.cmd(f'ip link set {vx} master {br}')
    leaf.cmd(f'ip link set {vx} up')

    for remote in remote_vteps:
        leaf.cmd(
            f'bridge fdb append 00:00:00:00:00:00 dev {vx} dst {remote}'
        )

    leaf.cmd(f'ip addr flush dev {br}')
    leaf.cmd(f'ip addr add {gw_ip} dev {br}')

    return br, vx, subif

def disable_rp(node):
    """Tắt reverse-path filter cho mọi interface trong node."""
    node.cmd('for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done')

# ============================================================
# PART 4: ISP + MPLS / L3VPN CONNECT ALL BRANCHES
# ============================================================
# Yêu cầu: đã có sẵn các helper sau từ phần trên hoặc từ mpls.py:
#   - _apply_frr(node, lines)
#   - _prepare_mpls_kernel(node, interfaces)
#   - config_p_router(...)
#   - config_ce_router(...)
#   - LinuxRouter
# Nếu chưa có, copy lại từ mẫu mpls.py bạn đã gửi. :contentReference[oaicite:1]{index=1}

def _apply_frr(node, lines):
    conf_dir = f"/tmp/{node.name}"
    cmds = "\n".join(lines) + "\n"
    node.cmd(f"""vtysh --vty_socket {conf_dir} <<'VTYEOF'
enable
conf t
{cmds}end
write memory
VTYEOF
""")

def _prepare_mpls_kernel(node, interfaces):
    node.cmd("sysctl -w net.mpls.platform_labels=100000")
    node.cmd("sysctl -w net.mpls.conf.all.input=1")
    node.cmd("sysctl -w net.mpls.conf.default.input=1")
    node.cmd("sysctl -w net.ipv4.conf.all.rp_filter=0")
    node.cmd("sysctl -w net.ipv4.conf.default.rp_filter=0")
    for intf in interfaces:
        node.cmd(f"sysctl -w net.mpls.conf.{intf}.input=1")

def config_p_router(node, router_id, core_interfaces, ospf_networks):
    _prepare_mpls_kernel(node, core_interfaces)

    node.cmd(f"ip addr replace {router_id}/32 dev lo")
    node.cmd("ip link set lo up")

    lines = []
    lines += ["interface lo", f" ip address {router_id}/32", "exit"]

    for intf in core_interfaces:
        lines += [f"interface {intf}", " mpls ip", "exit"]

    lines += [
        "mpls ldp",
        f" router-id {router_id}",
        " address-family ipv4",
        f"  discovery transport-address {router_id}",
    ]
    for intf in core_interfaces:
        lines += [f"  interface {intf}"]
    lines += [" exit-address-family", "exit"]

    lines += [
        "router ospf",
        f" router-id {router_id}",
        " passive-interface lo",
    ]
    for net in ospf_networks:
        lines += [f" network {net} area 0"]
    lines += ["exit"]

    _apply_frr(node, lines)

def config_pe_router_l3vpn(
    node,
    router_id,
    core_interfaces,
    access_interface,
    access_ip,
    peer_loopbacks,
    ce_neighbor_ip,
    ce_asn,
    ospf_networks,
    vrf_name,
    asn=65000,
    rd="65000:1",
    rt="65000:1",
):
    _prepare_mpls_kernel(node, core_interfaces)

    node.cmd(f"ip addr replace {router_id}/32 dev lo")
    node.cmd("ip link set lo up")

    lines = []
    lines += ["interface lo", f" ip address {router_id}/32", "exit"]

    for intf in core_interfaces:
        lines += [f"interface {intf}", " mpls ip", "exit"]

    lines += [f"vrf {vrf_name}", "exit"]
    lines += [
        f"interface {access_interface}",
        f" vrf forwarding {vrf_name}",
        f" ip address {access_ip}",
        "exit",
    ]

    lines += [
        "mpls ldp",
        f" router-id {router_id}",
        " address-family ipv4",
        f"  discovery transport-address {router_id}",
    ]
    for intf in core_interfaces:
        lines += [f"  interface {intf}"]
    lines += [" exit-address-family", "exit"]

    lines += [
        "router ospf",
        f" router-id {router_id}",
        " passive-interface lo",
    ]
    for net in ospf_networks:
        lines += [f" network {net} area 0"]
    lines += ["exit"]

    lines += [
        f"router bgp {asn}",
        f" bgp router-id {router_id}",
        " no bgp default ipv4-unicast",
        " redistribute ospf 1" 
    ]
    for peer in peer_loopbacks:
        lines += [
            f" neighbor {peer} remote-as {asn}",
            f" neighbor {peer} update-source lo",
            f" neighbor {peer} send-community both",
        ]
    lines += [" address-family ipv4 vpn"]
    for peer in peer_loopbacks:
        lines += [f"  neighbor {peer} activate"]
    lines += [" exit-address-family", "exit"]

    lines += [
        f"router bgp {asn} vrf {vrf_name}",
        f" neighbor {ce_neighbor_ip} remote-as {ce_asn}",
        f" neighbor {ce_neighbor_ip} send-community both",
        " address-family ipv4 unicast",
        f"  rd vpn export {rd}",
        f"  rt vpn import {rt}",
        f"  rt vpn export {rt}",
        "  export vpn",
        "  import vpn",
        "  label vpn export auto",
        f"  neighbor {ce_neighbor_ip} activate",
        "  redistribute connected",
        " exit-address-family",
        "exit",
    ]

    _apply_frr(node, lines)

def config_ce_router_bgp(
    node,
    router_id,
    up_interfaces,          # list[str] - chỉ các cổng thật sự tồn tại
    pe_neighbor_ip,
    ce_asn,
    pe_asn=65000,
    advertise_networks=None,  # list[str]
):
    """
    CE chỉ cần:
    - loopback router-id
    - bật các interface cần dùng
    - BGP với PE
    - redistribute OSPF <-> BGP để LAN học được route VPN
    """
    if advertise_networks is None:
        advertise_networks = []

    node.cmd(f"ip addr replace {router_id}/32 dev lo")
    node.cmd("ip link set lo up")

    for intf in up_interfaces:
        node.cmd(f"ip link set {intf} up 2>/dev/null || true")

    lines = [
        "interface lo",
        f" ip address {router_id}/32",
        "exit",
        "router ospf",
        f" router-id {router_id}",
        " passive-interface lo",
        " redistribute bgp",
        "exit",
        f"router bgp {ce_asn}",
        f" bgp router-id {router_id}",
        f" neighbor {pe_neighbor_ip} remote-as {pe_asn}",
        " address-family ipv4 unicast",
        f"  neighbor {pe_neighbor_ip} activate",
        "  redistribute connected",
        "  redistribute ospf",
    ]

    for net in advertise_networks:
        lines.append(f"  network {net}")

    lines += [
        " exit-address-family",
        "exit",
    ]

    _apply_frr(node, lines)

class LinuxRouter(Node):
    """CE router đơn giản: chỉ bật IP forwarding."""
    def config(self, **params):
        super().config(**params)

        # Kernel forwarding
        self.cmd('sysctl -w net.ipv4.ip_forward=1')
        self.cmd('sysctl -w net.ipv4.conf.all.rp_filter=0')
        self.cmd('sysctl -w net.ipv4.conf.default.rp_filter=0')
        self.cmd('sysctl -w net.ipv4.conf.all.arp_ignore=0')
        self.cmd('sysctl -w net.ipv4.conf.all.arp_announce=0')

        self.cmd('sysctl -w net.ipv6.conf.all.forwarding=1')
        self.cmd('sysctl -w net.ipv6.conf.default.forwarding=1')
        self.cmd('sysctl -w net.ipv6.conf.all.disable_ipv6=0')
        self.cmd('sysctl -w net.ipv6.conf.default.disable_ipv6=0')

        # Kernel modules
        self.cmd('modprobe 8021q >/dev/null 2>&1 || true')
        self.cmd('modprobe vxlan >/dev/null 2>&1 || true')
        self.cmd('modprobe br_netfilter >/dev/null 2>&1 || true')
        self.cmd('modprobe mpls_gso >/dev/null 2>&1 || true')
        self.cmd('modprobe mpls_iptunnel >/dev/null 2>&1 || true')
        self.cmd('modprobe mpls_router >/dev/null 2>&1 || true')

        # MPLS sysctl
        self.cmd('sysctl -w net.mpls.platform_labels=100000')
        self.cmd('sysctl -w net.mpls.conf.all.input=1')
        self.cmd('sysctl -w net.mpls.conf.default.input=1')

        # FRR config dir
        self.confDir = f'/tmp/{self.name}'
        self.cmd(f'rm -rf {self.confDir} && mkdir -p {self.confDir}')
        self.cmd(f'chmod 755 {self.confDir}')

        base_conf = (
            f"hostname {self.name}\n"
            "log stdout\n"
            "no service integrated-vtysh-config\n"
            "service advanced-vty\n"
            "!\n"
            "line vty\n"
            " no login\n"
            "!\n"
        )

        for fn in ['zebra.conf', 'ospfd.conf', 'ldpd.conf', 'bgpd.conf', 'staticd.conf']:
            with open(f'{self.confDir}/{fn}', 'w') as f:
                f.write(base_conf)

        self.cmd(f'chown -R frr:frr {self.confDir}')

        # Start daemons
        self.cmd(
            f'/usr/lib/frr/zebra -d -u frr -g frr -A 127.0.0.1 '
            f'-f {self.confDir}/zebra.conf -i {self.confDir}/zebra.pid '
            f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}'
        )
        # time.sleep(0.2)

        self.cmd(
            f'/usr/lib/frr/ospfd -d -u frr -g frr -A 127.0.0.1 '
            f'-f {self.confDir}/ospfd.conf -i {self.confDir}/ospfd.pid '
            f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}'
        )
        # time.sleep(0.2)

        self.cmd(
            f'/usr/lib/frr/ldpd -d -u frr -g frr -A 127.0.0.1 '
            f'-f {self.confDir}/ldpd.conf -i {self.confDir}/ldpd.pid '
            f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}'
        )
        # time.sleep(0.2)

        self.cmd(
            f'/usr/lib/frr/bgpd -d -u frr -g frr -A 127.0.0.1 '
            f'-f {self.confDir}/bgpd.conf -i {self.confDir}/bgpd.pid '
            f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}'
        )
        # time.sleep(0.2)
        self.cmd(f'/usr/lib/frr/vrrpd  -d -u frr -g frr -A 127.0.0.1 '
                f'-f {self.confDir}/vrrpd.conf  -i {self.confDir}/vrrpd.pid '
                f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}')

        self.cmd(
            f'/usr/lib/frr/staticd -d -u frr -g frr -A 127.0.0.1 '
            f'-f {self.confDir}/staticd.conf -i {self.confDir}/staticd.pid '
            f'-z {self.confDir}/zserv.api --vty_socket {self.confDir}'
        )

    def set_loopback(self, ip_cidr):
        self.cmd(f'ip addr replace {ip_cidr} dev lo')
        self.cmd('ip link set lo up')

    def enable_mpls_on(self, interfaces):
        for intf in interfaces:
            self.cmd(f'sysctl -w net.mpls.conf.{intf}.input=1')
            self.cmd(f'ip link set {intf} up 2>/dev/null || true')

    def terminate(self):
        self.cmd('sysctl -w net.ipv4.ip_forward=0')
        self.cmd(f'kill `cat /tmp/{self.name}/vrrpd.pid` 2> /dev/null || true')
        self.cmd(f'kill `cat {self.confDir}/ldpd.pid` 2>/dev/null || true')
        self.cmd(f'kill `cat {self.confDir}/bgpd.pid` 2>/dev/null || true')
        self.cmd(f'kill `cat {self.confDir}/ospfd.pid` 2>/dev/null || true')
        self.cmd(f'kill `cat {self.confDir}/staticd.pid` 2>/dev/null || true')
        self.cmd(f'kill `cat {self.confDir}/zebra.pid` 2>/dev/null || true')
        super().terminate()

EXTRANET_CE_ROUTERS = ("ce1", "ce2", "ce3")
EXTRANET_PE_ROUTERS = ("pe1", "pe2", "pe3")
EXTRANET_P_ROUTERS = ("p1", "p2", "p3", "p4")
EXTRANET_ROUTERS = EXTRANET_CE_ROUTERS + EXTRANET_PE_ROUTERS + EXTRANET_P_ROUTERS

EXTRANET_IP_ASSIGNMENTS = [
    ("pe1", "pe1-ce", "10.100.1.1/30"),
    ("ce1", "ce1-wan", "10.100.1.2/30"),
    ("pe2", "pe2-ce", "10.100.2.1/30"),
    ("ce2", "ce2-wan", "10.100.2.2/30"),
    ("pe3", "pe3-ce", "10.100.3.1/30"),
    ("ce3", "ce3-wan", "10.100.3.2/30"),
    ("pe1", "pe1-p1", "10.0.0.17/30"),
    ("p1", "p1-pe1", "10.0.0.18/30"),
    ("pe1", "pe1-p3", "10.0.0.21/30"),
    ("p3", "p3-pe1", "10.0.0.22/30"),
    ("pe2", "pe2-p1", "10.0.0.25/30"),
    ("p1", "p1-pe2", "10.0.0.26/30"),
    ("pe2", "pe2-p2", "10.0.0.29/30"),
    ("p2", "p2-pe2", "10.0.0.30/30"),
    ("pe3", "pe3-p2", "10.0.0.33/30"),
    ("p2", "p2-pe3", "10.0.0.34/30"),
    ("pe3", "pe3-p4", "10.0.0.37/30"),
    ("p4", "p4-pe3", "10.0.0.38/30"),
    ("p1", "p1-p2", "10.0.0.1/30"),
    ("p2", "p2-p1", "10.0.0.2/30"),
    ("p1", "p1-p3", "10.0.0.9/30"),
    ("p3", "p3-p1", "10.0.0.10/30"),
    ("p2", "p2-p4", "10.0.0.5/30"),
    ("p4", "p4-p2", "10.0.0.6/30"),
    ("p3", "p3-p4", "10.0.0.13/30"),
    ("p4", "p4-p3", "10.0.0.14/30"),
    ("pe1", "lo", "1.1.1.1/32"),
    ("pe2", "lo", "2.2.2.2/32"),
    ("pe3", "lo", "3.3.3.3/32"),
    ("p1", "lo", "11.11.11.11/32"),
    ("p2", "lo", "12.12.12.12/32"),
    ("p3", "lo", "13.13.13.13/32"),
    ("p4", "lo", "14.14.14.14/32"),
]

EXTRANET_PE_VRFS = {
    "pe1": {"vrf": "BR1", "table": 10, "access_interface": "pe1-ce"},
    "pe2": {"vrf": "BR2", "table": 10, "access_interface": "pe2-ce"},
    "pe3": {"vrf": "BR3", "table": 10, "access_interface": "pe3-ce"},
}

EXTRANET_P_CONFIGS = [
    {
        "node": "p1",
        "router_id": "11.11.11.11",
        "core_interfaces": ["p1-pe1", "p1-pe2", "p1-p2", "p1-p3"],
        "ospf_networks": ["10.0.0.16/30", "10.0.0.24/30", "10.0.0.0/30", "10.0.0.8/30", "11.11.11.11/32"],
    },
    {
        "node": "p2",
        "router_id": "12.12.12.12",
        "core_interfaces": ["p2-pe2", "p2-pe3", "p2-p1", "p2-p4"],
        "ospf_networks": ["10.0.0.28/30", "10.0.0.32/30", "10.0.0.0/30", "10.0.0.4/30", "12.12.12.12/32"],
    },
    {
        "node": "p3",
        "router_id": "13.13.13.13",
        "core_interfaces": ["p3-pe1", "p3-p1", "p3-p4"],
        "ospf_networks": ["10.0.0.20/30", "10.0.0.8/30", "10.0.0.12/30", "13.13.13.13/32"],
    },
    {
        "node": "p4",
        "router_id": "14.14.14.14",
        "core_interfaces": ["p4-pe3", "p4-p2", "p4-p3"],
        "ospf_networks": ["10.0.0.36/30", "10.0.0.4/30", "10.0.0.12/30", "14.14.14.14/32"],
    },
]

EXTRANET_PE_CONFIGS = [
    {
        "node": "pe1",
        "router_id": "1.1.1.1",
        "core_interfaces": ["pe1-p1", "pe1-p3"],
        "access_interface": "pe1-ce",
        "access_ip": "10.100.1.1/30",
        "peer_loopbacks": ["2.2.2.2", "3.3.3.3"],
        "ce_neighbor_ip": "10.100.1.2",
        "ce_asn": 65101,
        "ospf_networks": ["10.0.0.16/30", "10.0.0.20/30", "1.1.1.1/32"],
        "vrf_name": "BR1",
        "asn": 65000,
        "rd": "65000:1",
        "rt": "65000:100",
    },
    {
        "node": "pe2",
        "router_id": "2.2.2.2",
        "core_interfaces": ["pe2-p1", "pe2-p2"],
        "access_interface": "pe2-ce",
        "access_ip": "10.100.2.1/30",
        "peer_loopbacks": ["1.1.1.1", "3.3.3.3"],
        "ce_neighbor_ip": "10.100.2.2",
        "ce_asn": 65102,
        "ospf_networks": ["10.0.0.24/30", "10.0.0.28/30", "2.2.2.2/32"],
        "vrf_name": "BR2",
        "asn": 65000,
        "rd": "65000:2",
        "rt": "65000:100",
    },
    {
        "node": "pe3",
        "router_id": "3.3.3.3",
        "core_interfaces": ["pe3-p2", "pe3-p4"],
        "access_interface": "pe3-ce",
        "access_ip": "10.100.3.1/30",
        "peer_loopbacks": ["1.1.1.1", "2.2.2.2"],
        "ce_neighbor_ip": "10.100.3.2",
        "ce_asn": 65103,
        "ospf_networks": ["10.0.0.32/30", "10.0.0.36/30", "3.3.3.3/32"],
        "vrf_name": "BR3",
        "asn": 65000,
        "rd": "65000:3",
        "rt": "65000:100",
    },
]

EXTRANET_CE_BGP_CONFIGS = [
    {
        "node": "ce1",
        "router_id": "192.168.0.1",
        "up_interfaces": ["ce1-eth0", "ce1-wan"],
        "pe_neighbor_ip": "10.100.1.1",
        "ce_asn": 65101,
        "pe_asn": 65000,
        "advertise_networks": ["192.168.0.0/24"],
    },
    {
        "node": "ce2",
        "router_id": "192.168.10.1",
        "up_interfaces": ["ce2-eth0", "ce2-eth1", "ce2-wan"],
        "pe_neighbor_ip": "10.100.2.1",
        "ce_asn": 65102,
        "pe_asn": 65000,
        "advertise_networks": ["192.168.10.0/24", "192.168.20.0/24", "192.168.30.0/24"],
    },
    {
        "node": "ce3",
        "router_id": "192.168.50.1",
        "up_interfaces": ["ce3-eth0", "ce3-wan"],
        "pe_neighbor_ip": "10.100.3.1",
        "ce_asn": 65103,
        "pe_asn": 65000,
        "advertise_networks": ["192.168.50.0/24", "192.168.51.0/24", "192.168.52.0/24"],
    },
]

EXTRANET_CE_ASNS = {
    cfg["node"]: cfg["ce_asn"]
    for cfg in EXTRANET_CE_BGP_CONFIGS
}

EXTRANET_CE_WAN_NETWORKS = {
    "ce1": "10.100.1.0/30",
    "ce2": "10.100.2.0/30",
    "ce3": "10.100.3.0/30",
}

EXTRANET_OSPF_ONLY_CONFIGS = {
    "ce1": ("101.101.101.101", [("10.100.1.0/30", "0"), ("192.168.0.0/24", "0")]),
    "ce2": ("102.102.102.102", [("10.100.2.0/30", "0")]),
    "ce3": ("103.103.103.103", [("10.100.3.0/30", "0")]),
    "pe1": ("31.31.31.31", [("10.100.1.0/30", "0"), ("10.0.0.16/30", "0"), ("10.0.0.20/30", "0"), ("1.1.1.1/32", "0")]),
    "pe2": ("32.32.32.32", [("10.100.2.0/30", "0"), ("10.0.0.24/30", "0"), ("10.0.0.28/30", "0"), ("2.2.2.2/32", "0")]),
    "pe3": ("33.33.33.33", [("10.100.3.0/30", "0"), ("10.0.0.32/30", "0"), ("10.0.0.36/30", "0"), ("3.3.3.3/32", "0")]),
    "p1": ("41.41.41.41", [("10.0.0.16/30", "0"), ("10.0.0.24/30", "0"), ("10.0.0.0/30", "0"), ("10.0.0.8/30", "0"), ("11.11.11.11/32", "0")]),
    "p2": ("42.42.42.42", [("10.0.0.28/30", "0"), ("10.0.0.32/30", "0"), ("10.0.0.0/30", "0"), ("10.0.0.4/30", "0"), ("12.12.12.12/32", "0")]),
    "p3": ("43.43.43.43", [("10.0.0.20/30", "0"), ("10.0.0.8/30", "0"), ("10.0.0.12/30", "0"), ("13.13.13.13/32", "0")]),
    "p4": ("44.44.44.44", [("10.0.0.36/30", "0"), ("10.0.0.4/30", "0"), ("10.0.0.12/30", "0"), ("14.14.14.14/32", "0")]),
}


def _get_extranet_node(net, name):
    return net.get(name)


def _set_ip(node, intf, cidr):
    node.cmd(f"ip addr replace {cidr} dev {intf}")
    node.cmd(f"ip link set {intf} up")


def _configure_extranet_ips(net):
    for node_name, intf, cidr in EXTRANET_IP_ASSIGNMENTS:
        _set_ip(_get_extranet_node(net, node_name), intf, cidr)


def _bring_up_extranet_interfaces(net):
    for name in EXTRANET_ROUTERS:
        node = _get_extranet_node(net, name)
        for intf in node.intfNames():
            if intf != "lo":
                node.cmd(f"ip link set {intf} up")


def _core_interfaces_for(name):
    for cfg in EXTRANET_P_CONFIGS + EXTRANET_PE_CONFIGS:
        if cfg["node"] == name:
            return cfg["core_interfaces"]
    return []


def _disable_mpls_kernel(node):
    node.cmd("ip -f mpls route flush 2>/dev/null || true")
    node.cmd("sysctl -w net.mpls.conf.all.input=0 >/dev/null 2>&1 || true")
    node.cmd("sysctl -w net.mpls.conf.default.input=0 >/dev/null 2>&1 || true")
    node.cmd("sysctl -w net.mpls.platform_labels=0 >/dev/null 2>&1 || true")
    for intf in node.intfNames():
        if intf != "lo":
            node.cmd(f"sysctl -w net.mpls.conf.{intf}.input=0 >/dev/null 2>&1 || true")


def _clear_core_frr(node, name):
    lines = []
    # for intf in _core_interfaces_for(name):
    #     lines += [f" interface {intf}", " no mpls ip", " exit"]
    
    if name in EXTRANET_PE_VRFS:
        vrf = EXTRANET_PE_VRFS[name]["vrf"]
        access_interface = EXTRANET_PE_VRFS[name]["access_interface"]
        lines += [
            f" no router bgp 65000 vrf {vrf}",
            " no router bgp 65000",
            # f" interface {access_interface}",
            # " no vrf forwarding",
            # " exit",
            # f" no vrf {vrf}",
        ]
    lines += [" no mpls ldp", " no router ospf"]

    _apply_frr(node, lines)


def _clear_ce_extranet_frr(node, name):
    asn = EXTRANET_CE_ASNS[name]
    if name == "ce1":
        _apply_frr(node, [f"no router bgp {asn}", "no router ospf"])
        return

    wan_network = EXTRANET_CE_WAN_NETWORKS[name]
    _apply_frr(
        node,
        [
            f"no router bgp {asn}",
            "router ospf",
            " no redistribute bgp",
            f" no network {wan_network} area 0",
            "exit",
        ],
    )


def _remove_extranet_vrfs(net):
    for pe_name, vrf_cfg in EXTRANET_PE_VRFS.items():
        pe = _get_extranet_node(net, pe_name)
        pe.cmd(f"ip link set {vrf_cfg['access_interface']} nomaster 2>/dev/null || true")
        pe.cmd(f"ip link del {vrf_cfg['vrf']} 2>/dev/null || true")


def _clear_extranet_routing_state(net):
    for name in EXTRANET_PE_ROUTERS + EXTRANET_P_ROUTERS:
        node = _get_extranet_node(net, name)
        _clear_core_frr(node, name)
        # _disable_mpls_kernel(node)

    for name in EXTRANET_CE_ROUTERS:
        node = _get_extranet_node(net, name)
        _clear_ce_extranet_frr(node, name)
        # _disable_mpls_kernel(node)

    _remove_extranet_vrfs(net)


def _configure_pe_vrfs(net):
    for pe_name, vrf_cfg in EXTRANET_PE_VRFS.items():
        pe = _get_extranet_node(net, pe_name)
        pe.cmd(f"ip link add {vrf_cfg['vrf']} type vrf table {vrf_cfg['table']} || true")
        pe.cmd(f"ip link set {vrf_cfg['vrf']} up")
        pe.cmd(f"ip link set {vrf_cfg['access_interface']} master {vrf_cfg['vrf']}")


def mpls_setup(net):
    """
    Cấu hình extranet theo MPLS/L3VPN như thiết lập ban đầu.
    Nếu trước đó đã gọi ip_routing_setup(), phần OSPF thuần ở extranet sẽ bị gỡ.
    OSPF intranet của CE2/CE3 được giữ lại.
    """
    info('*** [PART 4] Switching extranet to MPLS/L3VPN\n')
    _clear_extranet_routing_state(net)
    _configure_pe_vrfs(net)
    _configure_extranet_ips(net)

    config_p_router(
        net['p1'],
        "11.11.11.11",
        ["p1-pe1", "p1-pe2", "p1-p2", "p1-p3"],
        ["10.0.0.16/30", "10.0.0.24/30", "10.0.0.0/30", "10.0.0.8/30", "11.11.11.11/32"],
    )

    config_p_router(
        net['p2'],
        "12.12.12.12",
        ["p2-pe2", "p2-pe3", "p2-p1", "p2-p4"],
        ["10.0.0.28/30", "10.0.0.32/30", "10.0.0.0/30", "10.0.0.4/30", "12.12.12.12/32"],
    )

    config_p_router(
        net['p3'],
        "13.13.13.13",
        ["p3-pe1", "p3-p1", "p3-p4"],
        ["10.0.0.20/30", "10.0.0.8/30", "10.0.0.12/30", "13.13.13.13/32"],
    )

    config_pe_router_l3vpn(
        net['pe1'],
        router_id="1.1.1.1",
        core_interfaces=["pe1-p1", "pe1-p3"],
        access_interface="pe1-ce",
        access_ip="10.100.1.1/30",
        peer_loopbacks=["2.2.2.2", "3.3.3.3"],
        ce_neighbor_ip="10.100.1.2",
        ce_asn=65101,
        ospf_networks=["10.0.0.16/30", "10.0.0.20/30", "1.1.1.1/32"],
        vrf_name="BR1",
        asn=65000,
        rd="65000:1",
        rt="65000:100",
    )

    # PE2
    config_pe_router_l3vpn(
        net['pe2'],
        router_id="2.2.2.2",
        core_interfaces=["pe2-p1", "pe2-p2"],
        access_interface="pe2-ce",
        access_ip="10.100.2.1/30",
        peer_loopbacks=["1.1.1.1", "3.3.3.3"],
        ce_neighbor_ip="10.100.2.2",
        ce_asn=65102,
        ospf_networks=["10.0.0.24/30", "10.0.0.28/30", "2.2.2.2/32"],
        vrf_name="BR2",
        asn=65000,
        rd="65000:2",
        rt="65000:100",
    )

    # PE3
    config_pe_router_l3vpn(
        net['pe3'],
        router_id="3.3.3.3",
        core_interfaces=["pe3-p2", "pe3-p4"],
        access_interface="pe3-ce",
        access_ip="10.100.3.1/30",
        peer_loopbacks=["1.1.1.1", "2.2.2.2"],
        ce_neighbor_ip="10.100.3.2",
        ce_asn=65103,
        ospf_networks=["10.0.0.32/30", "10.0.0.36/30", "3.3.3.3/32"],
        vrf_name="BR3",
        asn=65000,
        rd="65000:3",
        rt="65000:100",
    )

    config_ce_router_bgp(
        net['ce1'],
        router_id="192.168.0.1",
        up_interfaces=["ce1-eth0", "ce1-wan"],
        pe_neighbor_ip="10.100.1.1",
        ce_asn=65101,
        pe_asn=65000,
        advertise_networks=["192.168.0.0/24"],
    )

    config_ce_router_bgp(
        net['ce2'],
        router_id="192.168.10.1",
        up_interfaces=["ce2-eth0", "ce2-eth1", "ce2-wan"],
        pe_neighbor_ip="10.100.2.1",
        ce_asn=65102,
        pe_asn=65000,
        advertise_networks=["192.168.10.0/24", "192.168.20.0/24", "192.168.30.0/24"],
    )

    config_ce_router_bgp(
        net['ce3'],
        router_id="192.168.50.1",
        up_interfaces=["ce3-eth0", "ce3-wan"],
        pe_neighbor_ip="10.100.3.1",
        ce_asn=65103,
        pe_asn=65000,
        advertise_networks=["192.168.50.0/24", "192.168.51.0/24", "192.168.52.0/24"],
    )

    _bring_up_extranet_interfaces(net)


def ip_routing_setup(net):
    """
    Flush MPLS/L3VPN/BGP/VRF ở extranet và chuyển CE-PE-P sang OSPF thường.
    Không xóa OSPF intranet đã cấu hình trong các chi nhánh.
    """
    info('*** [PART 4] Switching extranet to plain OSPF IP routing\n')
    _clear_extranet_routing_state(net)
    _configure_extranet_ips(net)

    for name in EXTRANET_ROUTERS:
        router_id, networks = EXTRANET_OSPF_ONLY_CONFIGS[name]
        config_ospf_via_vtysh(_get_extranet_node(net, name), router_id, networks)

    _bring_up_extranet_interfaces(net)


def build_topology():
    ####################
    # CHI NHANH 1
    ####################
    net = Mininet(controller=None, switch=OVSSwitch, link=TCLink, autoSetMacs=True)

    info('*** Adding router\n')
    ce1 = net.addHost('ce1', cls=LinuxRouter, ip=None)

    info('*** Adding switches\n')
    s1 = net.addSwitch('s1', cls=OVSSwitch, failMode='standalone')
    s2 = net.addSwitch('s2', cls=OVSSwitch, failMode='standalone')

    info('*** Adding hosts\n')
    staff_pc1 = net.addHost('staff_pc1', ip='192.168.0.11/24', defaultRoute='via 192.168.0.1')
    staff_pc2 = net.addHost('staff_pc2', ip='192.168.0.12/24', defaultRoute='via 192.168.0.1')
    staff_pc3 = net.addHost('staff_pc3', ip='192.168.0.13/24', defaultRoute='via 192.168.0.1')

    info('*** Creating links\n')
    net.addLink(ce1, s1, intfName1='ce1-eth0', intfName2='s1-eth1',bw=50,delay= 5.0)
    net.addLink(s1, s2, intfName1='s1-eth2', intfName2='s2-eth1',bw=30, delay= 5.0)
    net.addLink(s1, staff_pc1, intfName1='s1-eth3', intfName2='staff_pc1-eth0',bw=30, delay= 5.0)
    net.addLink(s1, staff_pc2, intfName1='s1-eth4', intfName2='staff_pc2-eth0',bw=30, delay= 5.0)
    net.addLink(s2, staff_pc3, intfName1='s2-eth2', intfName2='staff_pc3-eth0',bw=30, delay= 5.0)

    ####################
    # CHI NHANH 2
    ####################

    """
    Chi nhánh 2:
      CE2
       |
     Core1 --- Core2
      |  \     /  |
      |   \   /   |
     Dist1      Dist2
      |   |        |
      s3  s4       s5
     VLAN10 VLAN20 VLAN30
    """

    info('*** [PART 2] Adding branch-2 routers\n')
    ce2   = net.addHost('ce2',   cls=LinuxRouter, ip=None)
    core1 = net.addHost('core1', cls=LinuxRouter, ip=None)
    core2 = net.addHost('core2', cls=LinuxRouter, ip=None)
    dist1 = net.addHost('dist1', cls=LinuxRouter, ip=None)
    dist2 = net.addHost('dist2', cls=LinuxRouter, ip=None)

    info('*** [PART 2] Adding access switches\n')
    s3 = net.addSwitch('s3', cls=OVSSwitch, failMode='standalone')  # VLAN 10
    s4 = net.addSwitch('s4', cls=OVSSwitch, failMode='standalone')  # VLAN 20
    s5 = net.addSwitch('s5', cls=OVSSwitch, failMode='standalone')  # VLAN 30

    info('*** [PART 2] Adding hosts\n')
    hq_pc1    = net.addHost('hq_pc1',    ip='192.168.10.101/24', defaultRoute='via 192.168.10.1')
    hq_pc2    = net.addHost('hq_pc2',    ip='192.168.10.102/24', defaultRoute='via 192.168.10.1')
    admin_pc1 = net.addHost('admin_pc1', ip='192.168.20.101/24', defaultRoute='via 192.168.20.1')
    admin_pc2 = net.addHost('admin_pc2', ip='192.168.20.102/24', defaultRoute='via 192.168.20.1')
    guest_pc1 = net.addHost('guest_pc1', ip='192.168.30.101/24', defaultRoute='via 192.168.30.1')
    guest_pc2 = net.addHost('guest_pc2', ip='192.168.30.102/24', defaultRoute='via 192.168.30.1')

    info('*** [PART 2] Creating links\n')
    # CE2 <-> Core
    net.addLink(ce2, core1, intfName1='ce2-eth0',   intfName2='core1-eth0',bw=50, delay= 5.0)
    net.addLink(ce2, core2, intfName1='ce2-eth1',   intfName2='core2-eth0',bw=50, delay= 5.0)

    # Core <-> Dist
    net.addLink(core1, dist1, intfName1='core1-eth1', intfName2='dist1-eth0',bw=50)
    net.addLink(core1, dist2, intfName1='core1-eth2', intfName2='dist2-eth0',bw=50)
    net.addLink(core2, dist1, intfName1='core2-eth1', intfName2='dist1-eth1',bw=50)
    net.addLink(core2, dist2, intfName1='core2-eth2', intfName2='dist2-eth1',bw=50)

    # Dist <-> Access switches
    net.addLink(dist1, s3, intfName1='dist1-eth2', intfName2='s3-eth3',bw=35, delay= 5.0)
    net.addLink(dist1, s4, intfName1='dist1-eth3', intfName2='s4-eth3',bw=35, delay= 5.0)
    net.addLink(dist2, s5, intfName1='dist2-eth4', intfName2='s5-eth4',bw=35, delay= 5.0)

    # Access hosts
    net.addLink(s3, hq_pc1,    intfName1='s3-eth1', intfName2='hq_pc1-eth0',bw=35, delay= 5.0)
    net.addLink(s3, hq_pc2,    intfName1='s3-eth2', intfName2='hq_pc2-eth0',bw=35, delay= 5.0)
    net.addLink(s4, admin_pc1, intfName1='s4-eth1', intfName2='admin_pc1-eth0',bw=35, delay= 5.0)
    net.addLink(s4, admin_pc2, intfName1='s4-eth2', intfName2='admin_pc2-eth0',bw=35, delay= 5.0)
    net.addLink(s5, guest_pc1, intfName1='s5-eth1', intfName2='guest_pc1-eth0',bw=35, delay= 5.0)
    net.addLink(s5, guest_pc2, intfName1='s5-eth2', intfName2='guest_pc2-eth0',bw=35, delay= 5.0)


    ####################
    # CHI NHANH 3
    ####################

    """
    Chi nhánh 3: spine-leaf 2 lớp + VXLAN
      - spine1, spine2
      - b_leaf nối ra CE3
      - leaf1, leaf2, leaf3
      - VLAN 50: DNS
      - VLAN 51: DB
      - VLAN 52: WEB
    """

    info('*** [PART 3] Adding branch-3 routers\n')
    spine1 = net.addHost('spine1', cls=LinuxRouter, ip=None)
    spine2 = net.addHost('spine2', cls=LinuxRouter, ip=None)
    b_leaf = net.addHost('b_leaf', cls=LinuxRouter, ip=None)
    leaf1 = net.addHost('leaf1', cls=LinuxRouter, ip=None)
    leaf2 = net.addHost('leaf2', cls=LinuxRouter, ip=None)
    leaf3 = net.addHost('leaf3', cls=LinuxRouter, ip=None)
    ce3 = net.addHost('ce3', cls=LinuxRouter, ip=None)

    info('*** [PART 3] Adding access switches\n')
    s6 = net.addSwitch('s6', cls=OVSSwitch, failMode='standalone')
    s7 = net.addSwitch('s7', cls=OVSSwitch, failMode='standalone')
    s8 = net.addSwitch('s8', cls=OVSSwitch, failMode='standalone')

    info('*** [PART 3] Adding hosts\n')
    dns_srv1 = net.addHost('dns_srv1', ip='192.168.50.11/24', defaultRoute='via 192.168.50.1')
    db_srv1  = net.addHost('db_srv1',  ip='192.168.51.11/24', defaultRoute='via 192.168.51.1')
    dns_srv2 = net.addHost('dns_srv2', ip='192.168.50.12/24', defaultRoute='via 192.168.50.1')
    db_srv2  = net.addHost('db_srv2',  ip='192.168.51.12/24', defaultRoute='via 192.168.51.1')
    web_srv1 = net.addHost('web_srv1', ip='192.168.52.11/24', defaultRoute='via 192.168.52.1')
    web_srv2 = net.addHost('web_srv2', ip='192.168.52.12/24', defaultRoute='via 192.168.52.1')

    info('*** [PART 3] Creating links\n')
    # Access switches
    net.addLink(s6, dns_srv1, intfName1='s6-eth1', intfName2='dns_srv1-eth0',bw=50, delay= 2.0)
    net.addLink(s6, db_srv1,  intfName1='s6-eth2', intfName2='db_srv1-eth0',bw=50, delay= 2.0)
    net.addLink(s6, leaf1,    intfName1='s6-eth3', intfName2='leaf1-eth0',bw=50, delay= 1.0)

    net.addLink(s7, dns_srv2, intfName1='s7-eth1', intfName2='dns_srv2-eth0',bw=50, delay= 2.0)
    net.addLink(s7, db_srv2,  intfName1='s7-eth2', intfName2='db_srv2-eth0',bw=50, delay= 2.0)
    net.addLink(s7, leaf2,    intfName1='s7-eth3', intfName2='leaf2-eth0',bw=50, delay= 1.0)

    net.addLink(s8, web_srv1, intfName1='s8-eth1', intfName2='web_srv1-eth0',bw=50, delay= 2.0)
    net.addLink(s8, web_srv2, intfName1='s8-eth2', intfName2='web_srv2-eth0',bw=50, delay= 2.0)
    net.addLink(s8, leaf3,    intfName1='s8-eth3', intfName2='leaf3-eth0',bw=50, delay= 1.0)

    # Underlay spine-leaf
    net.addLink(spine1, leaf1, intfName1='spine1-eth0', intfName2='leaf1-eth1',bw=50)
    net.addLink(spine2, leaf1, intfName1='spine2-eth0', intfName2='leaf1-eth2',bw=50)

    net.addLink(spine1, leaf2, intfName1='spine1-eth1', intfName2='leaf2-eth1',bw=50)
    net.addLink(spine2, leaf2, intfName1='spine2-eth1', intfName2='leaf2-eth2',bw=50)

    net.addLink(spine1, leaf3, intfName1='spine1-eth2', intfName2='leaf3-eth1',bw=50)
    net.addLink(spine2, leaf3, intfName1='spine2-eth2', intfName2='leaf3-eth2',bw=50)

    # Border leaf ra ISP/PE ở phần 4
    net.addLink(spine1, b_leaf, intfName1='spine1-eth3', intfName2='b_leaf-eth0',bw=50)
    net.addLink(spine2, b_leaf, intfName1='spine2-eth3', intfName2='b_leaf-eth1',bw=50)
    net.addLink(b_leaf, ce3, intfName1='b_leaf-eth2', intfName2='ce3-eth0',bw=50, delay= 2.0)


    ####################
    # ISP
    ####################

    """
    ISP core theo sơ đồ:
      PE1 --- P1 --- P2 --- PE2
        \      \     /      /
         \      P3---P4    /
          \               PE3

    CE1/CE2/CE3 nối vào PE1/PE2/PE3.
    """
    info('*** [PART 4] Adding ISP/MPLS routers\n')
    pe1 = net.addHost('pe1', cls=LinuxRouter, ip=None)
    pe2 = net.addHost('pe2', cls=LinuxRouter, ip=None)
    pe3 = net.addHost('pe3', cls=LinuxRouter, ip=None)

    p1 = net.addHost('p1', cls=LinuxRouter, ip=None)
    p2 = net.addHost('p2', cls=LinuxRouter, ip=None)
    p3 = net.addHost('p3', cls=LinuxRouter, ip=None)
    p4 = net.addHost('p4', cls=LinuxRouter, ip=None)

    # CE <-> PE: dùng tên interface riêng, không dùng eth1/eth2
    net.addLink(ce1, pe1, intfName1='ce1-wan', intfName2='pe1-ce',bw=50, delay= 5.0)
    net.addLink(ce2, pe2, intfName1='ce2-wan', intfName2='pe2-ce',bw=50, delay= 5.0)
    net.addLink(ce3, pe3, intfName1='ce3-wan', intfName2='pe3-ce',bw=50, delay= 5.0)

    # PE <-> P
    net.addLink(pe1, p1, intfName1='pe1-p1', intfName2='p1-pe1',bw=50, delay= 5.0)
    net.addLink(pe1, p3, intfName1='pe1-p3', intfName2='p3-pe1',bw=50, delay= 5.0)

    net.addLink(pe2, p1, intfName1='pe2-p1', intfName2='p1-pe2',bw=50, delay= 5.0)
    net.addLink(pe2, p2, intfName1='pe2-p2', intfName2='p2-pe2',bw=50, delay= 5.0)

    net.addLink(pe3, p2, intfName1='pe3-p2', intfName2='p2-pe3',bw=50, delay= 5.0)
    net.addLink(pe3, p4, intfName1='pe3-p4', intfName2='p4-pe3',bw=50, delay= 5.0)

    # Core mesh
    net.addLink(p1, p2, intfName1='p1-p2', intfName2='p2-p1',bw=50, delay= 5.0)
    net.addLink(p1, p3, intfName1='p1-p3', intfName2='p3-p1',bw=50, delay= 5.0)
    net.addLink(p2, p4, intfName1='p2-p4', intfName2='p4-p2',bw=50, delay= 5.0)
    net.addLink(p3, p4, intfName1='p3-p4', intfName2='p4-p3',bw=50, delay= 5.0)
    ####################
    # START
    ####################
    info('*** Starting network\n')
    net.start()


    ####################
    # CHI NHANH 1
    ####################


    info('*** Configuring host interfaces\n')
    for h in [staff_pc1, staff_pc2, staff_pc3]:
        h.cmd('ip link set %s-eth0 up' % h.name)
        h.cmd('ip route replace default via 192.168.0.1')

    info('*** [PART 1] Branch 1 ready\n')


    ####################
    # CHI NHANH 2
    ####################


    info('*** [PART 2] Configuring access VLANs\n')
    configure_access_vlan(s3, 10, host_ports=[1, 2], uplink_port=3)
    configure_access_vlan(s4, 20, host_ports=[1, 2], uplink_port=3)
    configure_access_vlan(s5, 30, host_ports=[1, 2], uplink_port=3)


    s3.cmd(f'ovs-vsctl set port {s3.name}-eth3 trunks=10,20,30')
    s4.cmd(f'ovs-vsctl set port {s4.name}-eth3 trunks=10,20,30')
    s5.cmd(f'ovs-vsctl set port {s5.name}-eth3 trunks=10,20,30')

    info('*** [PART 2] Configuring router interfaces\n')
    # Underlay links
    ce2.cmd('ip addr add 10.20.0.1/30 dev ce2-eth0')
    core1.cmd('ip addr add 10.20.0.2/30 dev core1-eth0')

    ce2.cmd('ip addr add 10.20.0.5/30 dev ce2-eth1')
    core2.cmd('ip addr add 10.20.0.6/30 dev core2-eth0')

    core1.cmd('ip addr add 10.20.0.9/30  dev core1-eth1')
    dist1.cmd('ip addr add 10.20.0.10/30 dev dist1-eth0')

    core1.cmd('ip addr add 10.20.0.13/30 dev core1-eth2')
    dist2.cmd('ip addr add 10.20.0.14/30 dev dist2-eth0')

    core2.cmd('ip addr add 10.20.0.17/30 dev core2-eth1')
    dist1.cmd('ip addr add 10.20.0.18/30 dev dist1-eth1')

    core2.cmd('ip addr add 10.20.0.21/30 dev core2-eth2')
    dist2.cmd('ip addr add 10.20.0.22/30 dev dist2-eth1')

    # VLAN gateway interfaces on distribution layer
    configure_router_vlan_interface(dist1, 'dist1-eth2', 10, '192.168.10.1/24')
    configure_router_vlan_interface(dist1, 'dist1-eth3', 20, '192.168.20.1/24')
    configure_router_vlan_interface(dist2, 'dist2-eth4', 30, '192.168.30.1/24')


    info('*** [PART 2] Enabling OSPF\n')
    # Router-ID giả định theo sơ đồ
    config_ospf_via_vtysh(ce2,   '2.2.2.2', [
        ('10.20.0.0/30', '0'),
        ('10.20.0.4/30', '0'),
        
    ])

    config_ospf_via_vtysh(core1, '3.3.3.3', [
        ('10.20.0.0/30', '0'),
        ('10.20.0.8/30', '0'),
        ('10.20.0.12/30', '0'),
    ])

    config_ospf_via_vtysh(core2, '4.4.4.4', [
        ('10.20.0.4/30', '0'),
        ('10.20.0.16/30', '0'),
        ('10.20.0.20/30', '0'),
    ])

    config_ospf_via_vtysh(dist1, '5.5.5.5', [
        ('10.20.0.8/30', '0'),
        ('10.20.0.16/30', '0'),
        ('192.168.10.0/24', '0'),
        ('192.168.20.0/24', '0'),
        ('192.168.30.0/24', '0'),
    ])

    config_ospf_via_vtysh(dist2, '6.6.6.6', [
        ('10.20.0.12/30', '0'),
        ('10.20.0.10/30', '0'),
        ('10.20.0.20/30', '0'),
        ('192.168.30.0/24', '0'),
    ])

    info('*** [PART 2] Setting host routes\n')
    for h in [hq_pc1, hq_pc2, admin_pc1, admin_pc2, guest_pc1, guest_pc2]:
        h.cmd(f'ip link set {h.name}-eth0 up')
        h.cmd(f'ip route replace default via {h.params["defaultRoute"].split()[-1]}')

    info('*** [PART 2] Branch 2 ready\n')

    ####################
    # CHI NHANH 3
    ####################

    info('*** [PART 3] Configuring access VLANs\n')
    # s6: DNS VLAN 50, DB VLAN 51
    configure_access_vlan(s6, 50, host_ports=[1], uplink_port=3)
    configure_access_vlan(s6, 51, host_ports=[2], uplink_port=3)

    s6.cmd(f'ovs-vsctl set port {s6.name}-eth3 trunks=50,51,52')

    # s7: DNS VLAN 50, DB VLAN 51
    configure_access_vlan(s7, 50, host_ports=[1], uplink_port=3)
    configure_access_vlan(s7, 51, host_ports=[2], uplink_port=3)

    s7.cmd(f'ovs-vsctl set port {s7.name}-eth3 trunks=50,51,52')

    # s8: WEB VLAN 52
    configure_access_vlan(s8, 52, host_ports=[1, 2], uplink_port=3)

    s8.cmd(f'ovs-vsctl set port {s8.name}-eth3 trunks=50,51,52')

    info('*** [PART 3] Configuring underlay IPs\n')
    # Spine1
    spine1.cmd('ip addr add 10.0.1.1/30 dev spine1-eth0')
    spine1.cmd('ip addr add 10.0.3.1/30 dev spine1-eth1')
    spine1.cmd('ip addr add 10.0.5.1/30 dev spine1-eth2')
    spine1.cmd('ip addr add 10.0.7.1/30 dev spine1-eth3')
    spine1.cmd('ip addr add 10.255.255.11/32 dev lo')
    # for i in range(4):
    #     spine1.cmd(f'ip link set spine1-eth{i} mtu 1600')

    # Spine2
    spine2.cmd('ip addr add 10.0.2.1/30 dev spine2-eth0')
    spine2.cmd('ip addr add 10.0.4.1/30 dev spine2-eth1')
    spine2.cmd('ip addr add 10.0.6.1/30 dev spine2-eth2')
    spine2.cmd('ip addr add 10.0.8.1/30 dev spine2-eth3')
    spine2.cmd('ip addr add 10.255.255.12/32 dev lo')
    # for i in range(4):
    #     spine2.cmd(f'ip link set spine2-eth{i} mtu 1600')

    # Border leaf
    b_leaf.cmd('ip addr add 10.0.7.2/30 dev b_leaf-eth0')
    b_leaf.cmd('ip addr add 10.0.8.2/30 dev b_leaf-eth1')
    b_leaf.cmd('ip addr add 10.0.9.1/30 dev b_leaf-eth2')
    b_leaf.cmd('ip addr add 10.255.255.24/32 dev lo')

    # Leaf1
    leaf1.cmd('ip addr add 10.0.1.2/30 dev leaf1-eth1')
    leaf1.cmd('ip addr add 10.0.2.2/30 dev leaf1-eth2')
    leaf1.cmd('ip addr add 10.255.255.21/32 dev lo')

    # Leaf2
    leaf2.cmd('ip addr add 10.0.3.2/30 dev leaf2-eth1')
    leaf2.cmd('ip addr add 10.0.4.2/30 dev leaf2-eth2')
    leaf2.cmd('ip addr add 10.255.255.22/32 dev lo')

    # Leaf3
    leaf3.cmd('ip addr add 10.0.5.2/30 dev leaf3-eth1')
    leaf3.cmd('ip addr add 10.0.6.2/30 dev leaf3-eth2')
    leaf3.cmd('ip addr add 10.255.255.23/32 dev lo')

    # CE3
    ce3.cmd('ip addr add 10.0.9.2/30 dev ce3-eth0')

    ce3.cmd('ip link set ce3-eth0 up')

    info('*** [PART 3] Building VXLAN overlays\n')
    # Leaf1: VLAN 50 + 51, VXLAN sang leaf2
    _add_vlan_bridge_with_vxlan(
        leaf1, 'leaf1-eth0', 50, 5050, '10.255.255.21',
        remote_vteps=['10.255.255.22'],
        gw_ip='192.168.50.1/24'
    )
    _add_vlan_bridge_with_vxlan(
        leaf1, 'leaf1-eth0', 51, 5151, '10.255.255.21',
        remote_vteps=['10.255.255.22'],
        gw_ip='192.168.51.1/24'
    )

    # Leaf2: VLAN 50 + 51, VXLAN sang leaf1
    _add_vlan_bridge_with_vxlan(
        leaf2, 'leaf2-eth0', 50, 5050, '10.255.255.22',
        remote_vteps=['10.255.255.21'],
        gw_ip='192.168.50.1/24'
    )
    _add_vlan_bridge_with_vxlan(
        leaf2, 'leaf2-eth0', 51, 5151, '10.255.255.22',
        remote_vteps=['10.255.255.21'],
        gw_ip='192.168.51.1/24'
    )

    # Leaf3: VLAN 52 local
    leaf3.cmd('ip link del leaf3-eth0.52 2>/dev/null || true')
    leaf3.cmd('ip link add link leaf3-eth0 name leaf3-eth0.52 type vlan id 52')
    leaf3.cmd('ip link set leaf3-eth0.52 up')
    leaf3.cmd('ip link del br52 2>/dev/null || true')
    leaf3.cmd('ip link add br52 type bridge')
    leaf3.cmd('ip link set br52 type bridge stp_state 0')
    leaf3.cmd('ip link set br52 up')
    leaf3.cmd('ip link set leaf3-eth0.52 master br52')
    leaf3.cmd('ip addr add 192.168.52.1/24 dev br52')
    disable_rp(leaf3)

    disable_rp(leaf1)
    disable_rp(leaf2)
    disable_rp(b_leaf)

    info('*** [PART 3] Configuring OSPF underlay\n')
    config_ospf_via_vtysh(spine1, '11.11.11.11', [
        ('10.0.1.0/30', '0'),
        ('10.0.3.0/30', '0'),
        ('10.0.5.0/30', '0'),
        ('10.0.7.0/30', '0'),
        ('10.255.255.11/32', '0'),
    ])
    config_ospf_via_vtysh(spine2, '12.12.12.12', [
        ('10.0.2.0/30', '0'),
        ('10.0.4.0/30', '0'),
        ('10.0.6.0/30', '0'),
        ('10.0.8.0/30', '0'),
        ('10.255.255.12/32', '0'),
    ])
    config_ospf_via_vtysh(b_leaf, '24.24.24.24', [
        ('10.0.7.0/30', '0'),
        ('10.0.8.0/30', '0'),
        ('10.0.9.0/30', '0'),
        ('10.255.255.24/32', '0')
    ])
    config_ospf_via_vtysh(leaf1, '21.21.21.21', [
        ('10.0.1.0/30', '0'),
        ('10.0.2.0/30', '0'),
        ('10.255.255.21/32', '0'),
        ('192.168.50.0/24','0'),
        ('192.168.51.0/24','0'),
        ('192.168.52.0/24','0')
    ])
    config_ospf_via_vtysh(leaf2, '22.22.22.22', [
        ('10.0.3.0/30', '0'),
        ('10.0.4.0/30', '0'),
        ('10.255.255.22/32', '0'),
        ('192.168.50.0/24','0'),
        ('192.168.51.0/24','0'),
        ('192.168.52.0/24','0')
    ])
    config_ospf_via_vtysh(leaf3, '23.23.23.23', [
        ('10.0.5.0/30', '0'),
        ('10.0.6.0/30', '0'),
        ('10.255.255.23/32', '0'),
        ('192.168.50.0/24','0'),
        ('192.168.51.0/24','0'),
        ('192.168.52.0/24','0')
    ])
    config_ospf_via_vtysh(ce3, '25.25.25.25', [
        ('10.0.9.0/30', '0'),
    ])




    info('*** [PART 3] Setting host routes\n')
    for h in [dns_srv1, db_srv1, dns_srv2, db_srv2, web_srv1, web_srv2]:
        h.cmd(f'ip link set {h.name}-eth0 up')
        h.cmd(f'ip route replace default via {h.params["defaultRoute"].split()[-1]}')

    info('*** [PART 3] Branch 3 ready\n')

    ####################
    # ISP
    ####################


    # p1 đúng interface name
    p1.cmd('ip addr replace 10.0.0.18/30 dev p1-pe1')
    p1.cmd('ip addr replace 10.0.0.26/30 dev p1-pe2')
    p1.cmd('ip addr replace 10.0.0.1/30  dev p1-p2')
    p1.cmd('ip addr replace 10.0.0.9/30  dev p1-p3')
    p1.cmd('ip addr replace 11.11.11.11/32 dev lo')
    p1.cmd('ip link set lo up')

    # Core links
    pe1.cmd('ip addr add 10.0.0.17/30 dev pe1-eth1')
    p1.cmd('ip addr add 10.0.0.18/30 dev p1-eth0')

    pe1.cmd('ip addr add 10.0.0.21/30 dev pe1-eth2')
    p3.cmd('ip addr add 10.0.0.22/30 dev p3-eth0')

    pe2.cmd('ip addr add 10.0.0.25/30 dev pe2-eth1')
    p1.cmd('ip addr add 10.0.0.26/30 dev p1-eth1')

    pe2.cmd('ip addr add 10.0.0.29/30 dev pe2-eth2')
    p2.cmd('ip addr add 10.0.0.30/30 dev p2-eth0')

    pe3.cmd('ip addr add 10.0.0.33/30 dev pe3-eth1')
    p2.cmd('ip addr add 10.0.0.34/30 dev p2-eth1')

    pe3.cmd('ip addr add 10.0.0.37/30 dev pe3-eth2')
    p4.cmd('ip addr add 10.0.0.38/30 dev p4-eth0')

    p1.cmd('ip addr add 10.0.0.1/30 dev p1-eth2')
    p2.cmd('ip addr add 10.0.0.2/30 dev p2-eth2')
    p3.cmd('ip addr add 10.0.0.5/30 dev p3-eth1')
    p4.cmd('ip addr add 10.0.0.6/30 dev p4-eth1')

    p1.cmd('ip addr add 10.0.0.9/30 dev p1-eth3')
    p2.cmd('ip addr add 10.0.0.10/30 dev p2-eth3')
    p3.cmd('ip addr add 10.0.0.13/30 dev p3-eth2')
    p4.cmd('ip addr add 10.0.0.14/30 dev p4-eth2')

    # Loopbacks
    pe1.cmd('ip addr add 1.1.1.1/32 dev lo')
    pe2.cmd('ip addr add 2.2.2.2/32 dev lo')
    pe3.cmd('ip addr add 3.3.3.3/32 dev lo')

    p1.cmd('ip addr add 11.11.11.11/32 dev lo')
    p2.cmd('ip addr add 12.12.12.12/32 dev lo')
    p3.cmd('ip addr add 13.13.13.13/32 dev lo')
    p4.cmd('ip addr add 14.14.14.14/32 dev lo')

    def _set_ip(node, intf, cidr):
        node.cmd(f"ip addr replace {cidr} dev {intf}")
        node.cmd(f"ip link set {intf} up")

####VRF NAME
    pe1.cmd("ip link add BR1 type vrf table 10 || true")
    pe1.cmd("ip link set BR1 up")
    pe1.cmd("ip link set pe1-ce master BR1")

    pe2.cmd("ip link add BR2 type vrf table 10 || true")
    pe2.cmd("ip link set BR2 up")
    pe2.cmd("ip link set pe2-ce master BR2")

    
    pe3.cmd("ip link add BR3 type vrf table 10 || true")
    pe3.cmd("ip link set BR3 up")
    pe3.cmd("ip link set pe3-ce master BR3")

# ---------- IP plan ----------
# CE-PE links
    _set_ip(pe1, "pe1-ce", "10.100.1.1/30")
    _set_ip(ce1, "ce1-wan", "10.100.1.2/30")

    _set_ip(pe2, "pe2-ce", "10.100.2.1/30")
    _set_ip(ce2, "ce2-wan", "10.100.2.2/30")

    _set_ip(pe3, "pe3-ce", "10.100.3.1/30")
    _set_ip(ce3, "ce3-wan", "10.100.3.2/30")

    # Core links
    _set_ip(pe1, "pe1-p1", "10.0.0.17/30")
    _set_ip(p1,  "p1-pe1", "10.0.0.18/30")

    _set_ip(pe1, "pe1-p3", "10.0.0.21/30")
    _set_ip(p3,  "p3-pe1", "10.0.0.22/30")

    _set_ip(pe2, "pe2-p1", "10.0.0.25/30")
    _set_ip(p1,  "p1-pe2", "10.0.0.26/30")

    _set_ip(pe2, "pe2-p2", "10.0.0.29/30")
    _set_ip(p2,  "p2-pe2", "10.0.0.30/30")

    _set_ip(pe3, "pe3-p2", "10.0.0.33/30")
    _set_ip(p2,  "p2-pe3", "10.0.0.34/30")

    _set_ip(pe3, "pe3-p4", "10.0.0.37/30")
    _set_ip(p4,  "p4-pe3", "10.0.0.38/30")

    _set_ip(p1, "p1-p2", "10.0.0.1/30")
    _set_ip(p2, "p2-p1", "10.0.0.2/30")

    _set_ip(p1, "p1-p3", "10.0.0.9/30")
    _set_ip(p3, "p3-p1", "10.0.0.10/30")

    _set_ip(p2, "p2-p4", "10.0.0.5/30")
    _set_ip(p4, "p4-p2", "10.0.0.6/30")

    _set_ip(p3, "p3-p4", "10.0.0.13/30")
    _set_ip(p4, "p4-p3", "10.0.0.14/30")

    # Loopbacks
    _set_ip(pe1, "lo", "1.1.1.1/32")
    _set_ip(pe2, "lo", "2.2.2.2/32")
    _set_ip(pe3, "lo", "3.3.3.3/32")

    _set_ip(p1, "lo", "11.11.11.11/32")
    _set_ip(p2, "lo", "12.12.12.12/32")
    _set_ip(p3, "lo", "13.13.13.13/32")
    _set_ip(p4, "lo", "14.14.14.14/32")

    info('*** [PART 4] Switching extranet to MPLS/L3VPN\n')

    # ---------- CE default routes ----------
    # ===== P routers =====
    config_p_router(
        p1,
        "11.11.11.11",
        ["p1-pe1", "p1-pe2", "p1-p2", "p1-p3"],
        ["10.0.0.16/30", "10.0.0.24/30", "10.0.0.0/30", "10.0.0.8/30", "11.11.11.11/32"],
    )

    config_p_router(
        p2,
        "12.12.12.12",
        ["p2-pe2", "p2-pe3", "p2-p1", "p2-p4"],
        ["10.0.0.28/30", "10.0.0.32/30", "10.0.0.0/30", "10.0.0.4/30", "12.12.12.12/32"],
    )

    config_p_router(
        p3,
        "13.13.13.13",
        ["p3-pe1", "p3-p1", "p3-p4"],
        ["10.0.0.20/30", "10.0.0.8/30", "10.0.0.12/30", "13.13.13.13/32"],
    )

    config_p_router(
        p4,
        "14.14.14.14",
        ["p4-pe3", "p4-p2", "p4-p3"],
        ["10.0.0.36/30", "10.0.0.4/30", "10.0.0.12/30", "14.14.14.14/32"],
    )

    # ===== PE routers =====
    # PE1
    config_pe_router_l3vpn(
        pe1,
        router_id="1.1.1.1",
        core_interfaces=["pe1-p1", "pe1-p3"],
        access_interface="pe1-ce",
        access_ip="10.100.1.1/30",
        peer_loopbacks=["2.2.2.2", "3.3.3.3"],
        ce_neighbor_ip="10.100.1.2",
        ce_asn=65101,
        ospf_networks=["10.0.0.16/30", "10.0.0.20/30", "1.1.1.1/32"],
        vrf_name="BR1",
        asn=65000,
        rd="65000:1",
        rt="65000:100",
    )

    # PE2
    config_pe_router_l3vpn(
        pe2,
        router_id="2.2.2.2",
        core_interfaces=["pe2-p1", "pe2-p2"],
        access_interface="pe2-ce",
        access_ip="10.100.2.1/30",
        peer_loopbacks=["1.1.1.1", "3.3.3.3"],
        ce_neighbor_ip="10.100.2.2",
        ce_asn=65102,
        ospf_networks=["10.0.0.24/30", "10.0.0.28/30", "2.2.2.2/32"],
        vrf_name="BR2",
        asn=65000,
        rd="65000:2",
        rt="65000:100",
    )

    # PE3
    config_pe_router_l3vpn(
        pe3,
        router_id="3.3.3.3",
        core_interfaces=["pe3-p2", "pe3-p4"],
        access_interface="pe3-ce",
        access_ip="10.100.3.1/30",
        peer_loopbacks=["1.1.1.1", "2.2.2.2"],
        ce_neighbor_ip="10.100.3.2",
        ce_asn=65103,
        ospf_networks=["10.0.0.32/30", "10.0.0.36/30", "3.3.3.3/32"],
        vrf_name="BR3",
        asn=65000,
        rd="65000:3",
        rt="65000:100",
    )

    # ===== CE routers =====
    config_ce_router_bgp(
        ce1,
        router_id="192.168.0.1",
        up_interfaces=["ce1-eth0", "ce1-wan"],
        pe_neighbor_ip="10.100.1.1",
        ce_asn=65101,
        pe_asn=65000,
        advertise_networks=["192.168.0.0/24"],
    )

    config_ce_router_bgp(
        ce2,
        router_id="192.168.10.1",
        up_interfaces=["ce2-eth0", "ce2-eth1", "ce2-wan"],
        pe_neighbor_ip="10.100.2.1",
        ce_asn=65102,
        pe_asn=65000,
        advertise_networks=["192.168.10.0/24", "192.168.20.0/24", "192.168.30.0/24"],
    )

    config_ce_router_bgp(
        ce3,
        router_id="192.168.50.1",
        up_interfaces=["ce3-eth0", "ce3-wan"],
        pe_neighbor_ip="10.100.3.1",
        ce_asn=65103,
        pe_asn=65000,
        advertise_networks=["192.168.50.0/24", "192.168.51.0/24", "192.168.52.0/24"],
    )

    info('*** [PART 4] MPLS/L3VPN ready\n')

    ########DEFAULT##########

    for h in [ce1, ce2, ce3]:
        for intf in h.intfNames():
            if intf != "lo":
                h.cmd(f"ip link set {intf} up")

    for r in [pe1, pe2, pe3, p1, p2, p3, p4]:
        # bật các cổng có thể bị down bởi Mininet
        for intf in r.intfNames():
            if intf != 'lo':
                r.cmd(f'ip link set {intf} up')


    # info('*** Configuring CE1\n')
    ce1.cmd('ip addr add 192.168.0.1/24 dev ce1-eth0')
    ce1.cmd('ip link set ce1-eth0 up')

    
    info("CHO DOI KHOANG THOI GIAN OSPF/BGP/MPLS HOI TU!")
    time.sleep(30)


    info('*** Network ready\n')
    info("Các lệnh bật/tắt MPLS\n")
    info("mpls_setup: Chuyển sang định tuyến MPLS\n")
    info("ip_routing_setup: Chuyển sang định tuyến truyền thống (Không MPLS)\n")
    info("Các lệnh test:\n")
    info("test case 1: Kiểm tra ping kết nối đến các Hosts\n")
    info("test case 2: Kiểm tra Delay (RTT)\n")
    info("test case 3: Kiểm tra Jitter và Packet Loss khi tăng tải\n")
    info("test case 4: Kiểm tra Throughput\n")
    info("test case 5: Kiểm tra khả năng Scaling\n")
    info("test case 6: So sánh tổng quát hiệu năng giữa IP routing và MPLS (Label Switching)\n")
    info("test all: Test tất cả các case\n")
    info("Option test khác:\n")
    info("test pingall: Ping nhanh đến tất cả host\n")
    info("LƯU Ý: vị trí thư mục FRR trong class đang dùng là /usr/lib/frr/ nếu sử dụng /usr/lib/frr/ thì đổi lại trong code!\n")
    return net

if __name__ == '__main__':
    setLogLevel('info')
    os.system("sudo bash -c \'for i in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $i; done\'")
    net = build_topology()
    try:
        CustomCLI(net)
    finally:
        net.stop()
