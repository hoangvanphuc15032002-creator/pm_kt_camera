import requests
from requests.auth import HTTPDigestAuth

IP = "113.162.247.111"
PORT = 8880
USER = "admin"
PASS = "Xuancuong@!123"  # Điền mật khẩu của bạn

auth = HTTPDigestAuth(USER, PASS)

print("=== DÒ TÌM BẢNG LƯU TRỮ 21 KÊNH THẬT ===")

urls = {
    "RemoteDevice": f"http://{IP}:{PORT}/cgi-bin/configManager.cgi?action=getConfig&name=RemoteDevice",
    "VideoIn": f"http://{IP}:{PORT}/cgi-bin/configManager.cgi?action=getConfig&name=VideoIn",
    "Status": f"http://{IP}:{PORT}/cgi-bin/devVideoInput.cgi?action=getRemoteDeviceStatus"
}

for name, url in urls.items():
    print(f"\n--- Đang check bảng: {name} ---")
    try:
        r = requests.get(url, auth=auth, timeout=5)
        if r.status_code == 200:
            print(f"-> NVR trả về dữ liệu (Dài {len(r.text)} ký tự). Trích xuất 10 dòng đầu:")
            # Xóa các dòng trống để nhìn cho rõ
            lines = [l for l in r.text.split('\n') if l.strip()] 
            for line in lines[:10]:
                print("   " + line)
        else:
            print(f"-> NVR khóa bảng này (Mã lỗi: {r.status_code})")
    except Exception as e:
        print(f"-> Lỗi kết nối: {e}")