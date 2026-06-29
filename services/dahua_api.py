import requests
from requests.auth import HTTPDigestAuth, HTTPBasicAuth
import concurrent.futures
import re
import time

def check_nvr_status(address, port, username, password):
    url = f"http://{address}:{port}/cgi-bin/configManager.cgi?action=getConfig&name=ChannelTitle"
    try:
        r = requests.get(url, auth=HTTPDigestAuth(username, password), timeout=5, headers={"Connection": "close"})
        if r.status_code == 200:
            return {"is_online": True, "message": "Kết nối thành công!"}
        return {"is_online": False, "message": f"HTTP Error {r.status_code}"}
    except:
        return {"is_online": False, "message": "NVR Offline hoặc sai Port HTTP"}

def get_nvr_hdd_info(address, port, username, password):
    hdd_status = "Không xác định"
    hdd_capacity = "N/A"
    hdd_url = f"http://{address}:{port}/cgi-bin/storageDevice.cgi?action=getDeviceAllInfo"
    try:
        r_hdd = requests.get(hdd_url, auth=HTTPDigestAuth(username, password), timeout=5)
        if r_hdd.status_code == 200:
            total_bytes = 0
            used_bytes = 0
            has_error = False
            for line in r_hdd.text.split('\n'):
                if 'TotalBytes' in line:
                    try: total_bytes += float(line.split('=')[1])
                    except: pass
                elif 'UsedBytes' in line:
                    try: used_bytes += float(line.split('=')[1])
                    except: pass
                elif 'IsError' in line or 'State' in line:
                    val = line.split('=')[1].strip().lower()
                    if val in ['true', '1', '2', 'error']:
                        has_error = True
            if total_bytes > 0:
                total_gb = total_bytes / (1024 ** 3)
                used_gb = used_bytes / (1024 ** 3)
                free_gb = total_gb - used_gb
                percent_free = (free_gb / total_gb) * 100
                hdd_capacity = f"Trống: {free_gb:.1f} GB / {total_gb:.1f} GB ({percent_free:.1f}%)"
                if has_error: hdd_status = "Lỗi ổ cứng"
                else: hdd_status = "Đang hoạt động"
            else:
                hdd_status = "Không tìm thấy HDD"
                hdd_capacity = "0 GB"
    except Exception:
        pass
    return {"hdd_status": hdd_status, "hdd_capacity": hdd_capacity}

def scan_nvr_channels(address, port, username, password):
    auth = HTTPDigestAuth(username, password)
    session = requests.Session()
    session.auth = auth
    channels = {}
    for i in range(64):
        channels[i] = {"channel_number": i + 1, "name": f"Camera {i+1}", "ip_address": "", "port": 80, "username": "admin", "password": ""}
    try:
        r_cam = session.get(f"http://{address}:{port}/cgi-bin/configManager.cgi?action=getConfig&name=ChannelTitle", timeout=5)
        if r_cam.status_code == 200:
            for line in r_cam.text.split('\n'):
                if "Name=" in line and len(line.split("=", 1)) > 1:
                    try:
                        idx = int(line.split('[')[1].split(']')[0])
                        channels[idx]["name"] = line.split("=", 1)[1].strip()
                    except: pass
        r_rd = session.get(f"http://{address}:{port}/cgi-bin/configManager.cgi?action=getConfig&name=RemoteDevice", timeout=5)
        if r_rd.status_code == 200:
            for line in r_rd.text.split('\n'):
                if ".Address=" in line:
                    match = re.search(r'_(\d+)\.Address=(.*)', line)
                    if match: channels[int(match.group(1))]["ip_address"] = match.group(2).strip()
                elif ".HttpPort=" in line:
                    match = re.search(r'_(\d+)\.HttpPort=(\d+)', line)
                    if match: channels[int(match.group(1))]["port"] = int(match.group(2))
                elif ".UserName=" in line:
                    match = re.search(r'_(\d+)\.UserName=(.*)', line)
                    if match: channels[int(match.group(1))]["username"] = match.group(2).strip()
    except: pass
    
    result = []
    for idx, cam in channels.items():
        is_default_name = bool(re.match(r'^(cam|camera|ipc|channel)\s*\d*$', cam["name"].lower()))
        ip = cam["ip_address"]
        has_ip = ip and ip not in ["0.0.0.0", "127.0.0.1"]
        if has_ip or not is_default_name:
            if not has_ip:
                cam["ip_address"] = address
                cam["port"] = port
                cam["username"] = username
                cam["password"] = password 
            result.append(cam)
    return result

def _check_single_manual_camera(cam):
    ip = cam.get("ip"); port = cam.get("port"); user = cam.get("username"); pwd = cam.get("password")
    channel = cam.get("channel", 1); cam_id = cam.get("id")
    auth_digest = HTTPDigestAuth(user, pwd); auth_basic = HTTPBasicAuth(user, pwd)
    
    api_paths = [
        f"/cgi-bin/snapshot.cgi?channel={channel}", f"/cgi-bin/snapshot.cgi?channel=1",               
        f"/ISAPI/Streaming/channels/{channel * 100 + 1}/picture", f"/ISAPI/Streaming/channels/101/picture",                 
        f"/cgi-bin/viewer/video.jpg", f"/LAPI/V1.0/Channels/1/Media/Video/Streams/1/Snapshot",  
        f"/stream/snapshot.jpg", f"/snapshot.jpg", f"/jpg/image.jpg", f"/onvif/snapshot",                                       
    ]
    for path in api_paths:
        url = f"http://{ip}:{port}{path}"
        try:
            r = requests.get(url, auth=auth_digest, timeout=2.5)
            if r.status_code == 200: return {"id": cam_id, "status": "Online"}
            elif r.status_code == 401:
                r_basic = requests.get(url, auth=auth_basic, timeout=2.5)
                if r_basic.status_code == 200: return {"id": cam_id, "status": "Online"}
                elif r_basic.status_code == 401: return {"id": cam_id, "status": "Sai mật khẩu"}
        except requests.exceptions.RequestException: pass
        
    try:
        r_ping = requests.get(f"http://{ip}:{port}/", timeout=3)
        if r_ping.status_code in [200, 401, 403]: return {"id": cam_id, "status": "Online (Chỉ ping IP)"}
    except: return {"id": cam_id, "status": "Mất kết nối mạng"}
    return {"id": cam_id, "status": "Không hỗ trợ API / Lỗi 404"}

def check_manual_cameras(camera_list):
    """HÀM QUÉT MẠNG LAN: Quét đa luồng IP trực tiếp"""
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=30) as executor:
        futures = [executor.submit(_check_single_manual_camera, cam) for cam in camera_list]
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())
    return results

def check_cameras_via_nvr(nvr_ip, nvr_port, nvr_user, nvr_pwd, camera_list):
    """HÀM QUÉT MẠNG WAN (TỪ XA): Mượn đường truyền Đầu thu"""
    results = []
    session = requests.Session()
    session.auth = HTTPDigestAuth(nvr_user, nvr_pwd)
    
    for cam in camera_list:
        channel = cam.get("channel", 1) 
        cam_id = cam.get("id")
        snap_url = f"http://{nvr_ip}:{nvr_port}/cgi-bin/snapshot.cgi?channel={channel}"
        status = "Đang kiểm tra"
        
        try:
            r_snap = session.get(snap_url, timeout=10)
            if r_snap.status_code == 200:
                status = "Online"
            elif r_snap.status_code == 401:
                r_basic = requests.get(snap_url, auth=HTTPBasicAuth(nvr_user, nvr_pwd), timeout=5)
                if r_basic.status_code == 200: status = "Online"
                else: status = "Lỗi xác thực Đầu ghi"
            elif r_snap.status_code == 400:
                status = "Mất hình (Đứt cáp / Rớt mạng)"
            else:
                status = f"Mất kết nối (HTTP {r_snap.status_code})"
                
        except requests.exceptions.ReadTimeout:
            status = "Mạng từ xa phản hồi quá chậm"
        except Exception as e:
            status = f"Lỗi mạng ({type(e).__name__})"
            
        results.append({"id": cam_id, "status": status})
        time.sleep(0.2)
        
    session.close()
    return results