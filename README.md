
<div align="center">

# Metro Ethernet MAN với MPLS

**Thiết kế và mô phỏng mạng kết nối đa chi nhánh doanh nghiệp**

Mininet · Open vSwitch · FRRouting · MPLS L3VPN

</div>

## Tổng quan

Dự án xây dựng mô hình Metro Ethernet sử dụng MPLS để kết nối ba chi nhánh của một doanh nghiệp giả định thông qua mạng nhà cung cấp dịch vụ. Mỗi chi nhánh sử dụng một kiến trúc LAN khác nhau, tạo cơ sở để khảo sát kết nối và so sánh hiệu năng trong môi trường mô phỏng.

Topology được triển khai bằng **Mininet**, sử dụng **Open vSwitch** cho chuyển mạch ảo và **FRRouting (FRR)** cho các chức năng định tuyến. Các kịch bản kiểm thử thu thập thông tin về kết nối, độ trễ, jitter, mất gói, throughput và khả năng mở rộng.

## Sơ đồ hệ thống

![Sơ đồ kết nối ba chi nhánh qua mạng Metro Ethernet MPLS](img/Diagram.png)

*Sơ đồ tổng quan gồm ba chi nhánh và mạng nhà cung cấp với các router CE, PE và P.*

| Khu vực | Kiến trúc và vai trò |
| --- | --- |
| Chi nhánh 1 | Mạng phẳng phục vụ nhóm người dùng quy mô nhỏ. |
| Chi nhánh 2 | Mạng ba lớp với các tầng core, distribution và access; phân đoạn bằng VLAN. |
| Chi nhánh 3 | Mạng spine–leaf cho các máy chủ; sử dụng VLAN và VXLAN. |
| Nhà cung cấp | Hạ tầng P/PE kết nối các CE; sử dụng MPLS, LDP và L3VPN. |

Mô hình sử dụng OSPF trong các phần mạng nội bộ và mạng lõi, BGP cho kết nối định tuyến liên quan đến VPN, cùng ECMP ở các khu vực có nhiều đường đi. Chi tiết thiết kế, địa chỉ và kết quả thực nghiệm được trình bày trong [báo cáo](report.pdf).

## Công nghệ và công cụ

- **Mininet, Open vSwitch:** xây dựng host, switch, liên kết và topology ảo.
- **Linux networking:** network namespace, bridge, VLAN, VXLAN, VRF và các module MPLS.
- **FRRouting:** các daemon phục vụ OSPF, BGP, LDP và định tuyến.
- **Python, NumPy, Matplotlib:** điều khiển topology, xử lý và trực quan hóa kết quả.
- **ping, iperf3, hping3, traceroute:** khảo sát kết nối và hiệu năng.

## Cấu trúc repository

~~~text
.
├── img/
│   ├── Diagram.png        # Sơ đồ tổng quan
│   └── results/           # Biểu đồ trích từ báo cáo
├── source/
│   ├── topology.py        # Xây dựng topology và CLI tùy chỉnh
│   └── test.py            # Các kịch bản kiểm thử, xuất kết quả
├── report.pdf             # Báo cáo thiết kế và thực nghiệm
├── Slide.pdf              # Slide trình bày
└── README.md
~~~

## Chuẩn bị môi trường

Báo cáo sử dụng Ubuntu 20.04 LTS và Mininet 2.3.0 dev6. Cần một môi trường Linux có quyền `sudo`, Mininet, Open vSwitch, FRR, Python 3 cùng NumPy và Matplotlib. Cài thêm `iperf3`, `ping`, `hping3` và `traceroute` để chạy các phép đo; kernel cần hỗ trợ VLAN, VXLAN, VRF và MPLS.

Ví dụ với hệ thống Ubuntu/Debian có sẵn các gói tương ứng:

~~~bash
sudo apt update
sudo apt install mininet openvswitch-switch frr python3-numpy python3-matplotlib \
  iproute2 iputils-ping iperf3 hping3 traceroute
~~~

Kiểm tra các daemon FRR `zebra`, `ospfd`, `ldpd`, `bgpd`, `vrrpd` và `staticd`. Mã nguồn hiện gọi chúng từ `/usr/lib/frr/`; nếu bản phân phối cài ở vị trí khác, cần điều chỉnh đường dẫn trong lớp `LinuxRouter` của [source/topology.py](source/topology.py). Cần có người dùng và nhóm hệ thống `frr`.

> Chạy trong máy ảo hoặc môi trường lab riêng: script cần quyền quản trị, nạp module kernel và thay đổi cấu hình mạng. Cụ thể, khi khởi chạy, script đặt `rp_filter` về 0 cho các interface IPv4 trên máy đang chạy; việc này có thể ảnh hưởng đến mạng của máy đó.

## Khởi chạy topology

Từ thư mục gốc của repository:

~~~bash
sudo python3 source/topology.py
~~~

Script dựng các node và liên kết, cấu hình mạng rồi chờ khoảng 30 giây để các giao thức hội tụ trước khi mở Mininet CLI. Thời gian hội tụ thực tế có thể khác tùy môi trường.

Một số lệnh tại dấu nhắc `mininet>`:

~~~text
test pingall       # Ping nhanh giữa các host đầu cuối
test case 1        # Ma trận kết nối
test case 2        # Độ trễ / RTT
test case 3        # Jitter và mất gói
test case 4        # Throughput
test case 5        # Khả năng mở rộng
test case 6        # So sánh MPLS/L3VPN và IP routing
test all           # Chạy bộ kiểm thử
mpls_setup         # Chuyển extranet sang MPLS/L3VPN
ip_routing_setup   # Chuyển extranet sang định tuyến IP
exit               # Thoát CLI và dừng mạng
~~~

Các lệnh chuyển chế độ thay đổi cấu hình định tuyến của mô hình; cần chờ mạng hội tụ trước khi đo. Kết quả của các phép đo được ghi vào thư mục `results/` **tương đối với thư mục chạy lệnh**, dưới dạng PNG, CSV, JSON hoặc TXT tùy bài kiểm thử.

### Giới hạn hiện tại của bài so sánh MPLS/IP

Trong phiên bản mã nguồn hiện có, `test case 6` gọi hàm tải cấu hình từ module `topo4`, nhưng repository chỉ chứa `source/topology.py`. Vì vậy bài so sánh này sẽ báo lỗi import nếu chưa điều chỉnh mã hoặc cung cấp module tương ứng; `test all` cũng có thể ghi cảnh báo ở bước đó. Hãy kiểm tra log và kết quả từng bài thay vì chỉ dựa vào thông báo hoàn tất.

Nếu một lần chạy bị gián đoạn và để lại tài nguyên Mininet, có thể dùng `sudo mn -c` để dọn dẹp; lệnh này ảnh hưởng tới tài nguyên Mininet trên máy, nên chỉ chạy trong môi trường lab phù hợp.

## Hình ảnh kết quả thực nghiệm

Các biểu đồ sau được trích từ báo cáo và phản ánh số liệu của lần thực nghiệm trong báo cáo.

**So sánh throughput**

![Throughput của một luồng và nhiều luồng](img/results/throughput.png)

**MPLS/L3VPN và định tuyến IP**

![So sánh MPLS L3VPN và định tuyến IP](img/results/mpls-vs-ip.png)

Kết quả phụ thuộc vào môi trường mô phỏng và kịch bản đo. Xem [báo cáo](report.pdf) để biết phương pháp và phân tích chi tiết.

## Tài liệu dự án

- [Báo cáo thiết kế và thực nghiệm](report.pdf): cơ sở lý thuyết, quy hoạch hệ thống, triển khai và kết quả.
- [Slide trình bày](Slide.pdf): nội dung thuyết trình của dự án.
- [Sơ đồ mạng](img/Diagram.png): hình topology tổng quan.

Các kết quả trong báo cáo phản ánh môi trường mô phỏng và kịch bản đo được sử dụng tại thời điểm thực nghiệm; chúng có thể thay đổi theo tài nguyên máy, cấu hình và phiên bản phần mềm.

## Thông tin thực hiện

- **Tác giả:** Cao Thông Thái
- **Giảng viên hướng dẫn:** ThS. Lê Viết Thanh
- **Đơn vị:** Khoa Công nghệ Thông tin, Trường Đại học Tôn Đức Thắng
- **Năm:** 2026

