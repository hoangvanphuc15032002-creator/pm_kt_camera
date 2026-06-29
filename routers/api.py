from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, HTTPException
from sqlalchemy.orm import Session
import models
from database import get_db
import httpx
import asyncio
import base64
import datetime
from pydantic import BaseModel
from typing import List
from services.dahua_api import check_nvr_status, get_nvr_hdd_info, check_manual_cameras, check_cameras_via_nvr, scan_nvr_channels

router = APIRouter(prefix="/api", tags=["API"])

global_client = httpx.AsyncClient(verify=False, timeout=2.0)

class CameraCreate(BaseModel):
    name: str = ""
    ip_address: str
    port: int
    username: str
    password: str = ""
    channel_number: int = 1
    is_remote: bool = False

class BulkCameraCreate(BaseModel):
    cameras: List[CameraCreate]

class StaffCreate(BaseModel):
    name: str
    telegram_id: str = ""
    phone: str = ""

class IncidentResolve(BaseModel):
    is_resolved: bool
    notes: str
    resolved_by_id: int = None

class ShiftRecordCreate(BaseModel):
    date_str: str
    shift_type: str
    checker_id: int

# ==================== API QUẢN LÝ ĐẦU GHI (NVR) VÀ CAMERA ====================
@router.get("/nvrs/")
def get_nvrs_list(db: Session = Depends(get_db)):
    nvrs = db.query(models.NVR).all()
    result = []
    for nvr in nvrs:
        cams = [{"id": c.id, "channel_number": c.channel_number, "name": c.name, "status": c.status, "is_special": c.is_special} for c in nvr.cameras]
        result.append({
            "id": nvr.id, "name": nvr.name, "device_address": nvr.device_address, "port": nvr.port,
            "is_online": nvr.is_online, "hdd_status": nvr.hdd_status, "hdd_capacity": nvr.hdd_capacity,
            "cameras": cams
        })
    return result

@router.post("/nvrs/force-scan")
async def force_scan_nvrs(db: Session = Depends(get_db)):
    nvrs = db.query(models.NVR).all()
    for nvr in nvrs:
        nvr_status = await asyncio.to_thread(check_nvr_status, nvr.device_address, nvr.port, nvr.username, nvr.password)
        nvr.is_online = nvr_status["is_online"]
        
        hdd_info = await asyncio.to_thread(get_nvr_hdd_info, nvr.device_address, nvr.port, nvr.username, nvr.password)
        nvr.hdd_status = hdd_info["hdd_status"]
        nvr.hdd_capacity = hdd_info["hdd_capacity"]

        db_cams = db.query(models.Camera).filter(models.Camera.nvr_id == nvr.id).all()
        if not db_cams: continue
            
        local_cams = [c for c in db_cams if not c.is_remote]
        remote_cams = [c for c in db_cams if c.is_remote]
        
        scan_tasks = []
        if local_cams:
            cam_payloads_local = [{"id": c.id, "ip": c.ip_address, "port": c.port, "username": c.username, "password": c.password, "channel": c.channel_number} for c in local_cams]
            scan_tasks.append(asyncio.to_thread(check_manual_cameras, cam_payloads_local))
        if remote_cams:
            cam_payloads_remote = [{"id": c.id, "channel": c.channel_number} for c in remote_cams]
            scan_tasks.append(asyncio.to_thread(check_cameras_via_nvr, nvr.device_address, nvr.port, nvr.username, nvr.password, cam_payloads_remote))
            
        scan_results = []
        if scan_tasks:
            results = await asyncio.gather(*scan_tasks)
            for res_list in results: scan_results.extend(res_list)
        
        for res in scan_results:
            for db_cam in db_cams:
                if db_cam.id == res["id"]:
                    db_cam.status = res["status"]
                    if db_cam.status not in ["Online"] and not db_cam.is_special and "Online" not in db_cam.status:
                        active_inc = db.query(models.Incident).filter(models.Incident.nvr_name == nvr.name, models.Incident.camera_name == db_cam.name, models.Incident.is_resolved == False).first()
                        if not active_inc: db.add(models.Incident(nvr_name=nvr.name, camera_name=db_cam.name, incident_type=db_cam.status, start_time=datetime.datetime.now()))
                        else: active_inc.incident_type = db_cam.status
                    break
    db.commit()
    return {"message": "Đã quét thành công"}

@router.post("/nvrs/")
def create_nvr(name: str, add_method: str, address: str, port: int, user: str, pwd: str = "", site_ip: str = None, db: Session = Depends(get_db)):
    try:
        new_nvr = models.NVR(name=name, add_method=add_method, device_address=address, port=port, username=user, password=pwd, site_ip=site_ip if site_ip else None, hdd_status="Đang xử lý...", hdd_capacity="")
        db.add(new_nvr)
        db.commit()
        return {"message": "Thêm thiết bị thành công"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/nvrs/{nvr_id}")
def update_nvr(nvr_id: int, name: str, add_method: str, address: str, port: int, user: str, pwd: str = "", site_ip: str = None, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    if not nvr: raise HTTPException(status_code=404)
    nvr.name = name; nvr.device_address = address; nvr.port = port; nvr.username = user; nvr.site_ip = site_ip
    if pwd: nvr.password = pwd
    db.commit()
    return {"message": "Cập nhật thành công"}

@router.delete("/nvrs/{nvr_id}")
def delete_nvr(nvr_id: int, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    db.delete(nvr); db.commit()
    return {"message": "Đã xóa"}

@router.get("/nvrs/{nvr_id}/scan-channels")
async def api_scan_nvr_channels(nvr_id: int, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    return await asyncio.to_thread(scan_nvr_channels, nvr.device_address, nvr.port, nvr.username, nvr.password)

@router.post("/nvrs/{nvr_id}/cameras/bulk")
def add_bulk_cameras(nvr_id: int, payload: BulkCameraCreate, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    for cam_data in payload.cameras:
        new_cam = models.Camera(nvr_id=nvr.id, name=cam_data.name, ip_address=cam_data.ip_address, port=cam_data.port, username=cam_data.username, password=cam_data.password, channel_number=cam_data.channel_number, status="Đang kiểm tra", is_remote=cam_data.is_remote)
        db.add(new_cam)
    db.commit()
    return {"message": "Thêm hàng loạt thành công"}

@router.get("/nvrs/{nvr_id}/cameras")
def get_nvr_cameras(nvr_id: int, db: Session = Depends(get_db)):
    cams = db.query(models.Camera).filter(models.Camera.nvr_id == nvr_id).order_by(models.Camera.channel_number).all()
    return [{"id": c.id, "name": c.name, "ip_address": c.ip_address, "port": c.port, "username": c.username, "channel_number": c.channel_number, "status": c.status, "is_remote": c.is_remote} for c in cams]

@router.post("/nvrs/{nvr_id}/cameras")
def add_manual_camera(nvr_id: int, cam_data: CameraCreate, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    new_cam = models.Camera(nvr_id=nvr.id, name=cam_data.name, ip_address=cam_data.ip_address, port=cam_data.port, username=cam_data.username, password=cam_data.password, channel_number=cam_data.channel_number, status="Đang kiểm tra", is_remote=cam_data.is_remote)
    db.add(new_cam); db.commit()
    return {"message": "Thêm thành công!"}

@router.put("/cameras/{cam_id}")
def update_manual_camera(cam_id: int, cam_data: CameraCreate, db: Session = Depends(get_db)):
    cam = db.query(models.Camera).filter(models.Camera.id == cam_id).first()
    cam.name = cam_data.name; cam.ip_address = cam_data.ip_address; cam.port = cam_data.port; cam.username = cam_data.username
    if cam_data.password: cam.password = cam_data.password
    cam.channel_number = cam_data.channel_number; cam.status = "Đang kiểm tra"
    cam.is_remote = cam_data.is_remote
    db.commit()
    return {"message": "Cập nhật thành công!"}

@router.delete("/cameras/{cam_id}")
def delete_camera(cam_id: int, db: Session = Depends(get_db)):
    cam = db.query(models.Camera).filter(models.Camera.id == cam_id).first()
    db.delete(cam); db.commit()
    return {"message": "Đã xóa Camera"}

@router.put("/cameras/{cam_id}/toggle-special")
def toggle_camera_special(cam_id: int, db: Session = Depends(get_db)):
    camera = db.query(models.Camera).filter(models.Camera.id == cam_id).first()
    camera.is_special = not camera.is_special; db.commit()
    return {"is_special": camera.is_special}

@router.websocket("/ws/live/camera/{cam_id}")
async def live_stream_camera_ws(websocket: WebSocket, cam_id: int, db: Session = Depends(get_db)):
    await websocket.accept()
    cam = db.query(models.Camera).filter(models.Camera.id == cam_id).first()
    if not cam:
        await websocket.close()
        return

    # KIỂM TRA MẠNG ĐỂ ROUTE HÌNH ẢNH
    if cam.is_remote and cam.nvr:
        working_url = f"http://{cam.nvr.device_address}:{cam.nvr.port}/cgi-bin/snapshot.cgi?channel={cam.channel_number}"
        working_auth = httpx.DigestAuth(cam.nvr.username, cam.nvr.password)
    else:
        auth_digest = httpx.DigestAuth(cam.username, cam.password)
        auth_basic = httpx.BasicAuth(cam.username, cam.password)
        api_paths = [
            f"/cgi-bin/snapshot.cgi?channel={cam.channel_number}", f"/cgi-bin/snapshot.cgi?channel=1",         
            f"/ISAPI/Streaming/channels/{cam.channel_number * 100 + 1}/picture", f"/ISAPI/Streaming/channels/101/picture",   
            f"/cgi-bin/viewer/video.jpg", f"/LAPI/V1.0/Channels/1/Media/Video/Streams/1/Snapshot", 
            f"/stream/snapshot.jpg", f"/snapshot.jpg", f"/jpg/image.jpg", f"/onvif/snapshot"                          
        ]

        working_url = None
        working_auth = None
        for path in api_paths:
            test_url = f"http://{cam.ip_address}:{cam.port}{path}"
            try:
                res = await global_client.get(test_url, auth=auth_digest)
                if res.status_code == 200:
                    working_url = test_url; working_auth = auth_digest; break
                elif res.status_code == 401:
                    res_basic = await global_client.get(test_url, auth=auth_basic)
                    if res_basic.status_code == 200:
                        working_url = test_url; working_auth = auth_basic; break
            except Exception:
                pass

    if not working_url:
        await websocket.close()
        return

    try:
        while True:
            res = await global_client.get(working_url, auth=working_auth)
            if res.status_code == 401 and cam.is_remote and cam.nvr:
                working_auth = httpx.BasicAuth(cam.nvr.username, cam.nvr.password)
                res = await global_client.get(working_url, auth=working_auth)
                
            if res.status_code == 200:
                img_b64 = base64.b64encode(res.content).decode('utf-8')
                await websocket.send_json({"image": img_b64})
            await asyncio.sleep(0.01) 
    except Exception:
        await websocket.close()

# ==================== CÁC API CÒN LẠI BÊN DƯỚI (NHÂN SỰ, BÁO CÁO) ====================
@router.get("/staff/")
def get_staff_list(db: Session = Depends(get_db)):
    return db.query(models.ITStaff).order_by(models.ITStaff.id).all()

@router.post("/staff/")
def create_staff(staff: StaffCreate, db: Session = Depends(get_db)):
    db.add(models.ITStaff(name=staff.name, telegram_id=staff.telegram_id, phone=staff.phone))
    db.commit()
    return {"message": "Thêm nhân viên thành công"}

@router.put("/staff/{staff_id}")
def update_staff(staff_id: int, staff: StaffCreate, db: Session = Depends(get_db)):
    s = db.query(models.ITStaff).filter(models.ITStaff.id == staff_id).first()
    s.name = staff.name; s.telegram_id = staff.telegram_id; s.phone = staff.phone
    db.commit()
    return {"message": "Cập nhật thành công"}

@router.delete("/staff/{staff_id}")
def delete_staff(staff_id: int, db: Session = Depends(get_db)):
    s = db.query(models.ITStaff).filter(models.ITStaff.id == staff_id).first()
    db.delete(s); db.commit()
    return {"message": "Đã xóa"}

@router.get("/shift-dashboard/")
def get_shift_dashboard(start_date: str = None, end_date: str = None, db: Session = Depends(get_db)):
    if start_date and end_date:
        start_dt = datetime.datetime.strptime(start_date, "%Y-%m-%d").date()
        end_dt = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
        if start_dt > end_dt: start_dt, end_dt = end_dt, start_dt
    else:
        end_dt = datetime.datetime.now().date()
        start_dt = end_dt - datetime.timedelta(days=6)
        
    delta = end_dt - start_dt
    dates = [end_dt - datetime.timedelta(days=i) for i in range(delta.days + 1)]
    
    staff_list = db.query(models.ITStaff).all()
    staffs = [{"id": s.id, "name": s.name} for s in staff_list]
    dashboard = []
    
    for d in dates:
        date_str = d.strftime("%Y-%m-%d")
        display_date = d.strftime("%d/%m/%Y")
        
        shifts = [
            {"name": "Sáng", "time": "7h", "start_hour": 0, "end_hour": 13},
            {"name": "Chiều", "time": "14h", "start_hour": 14, "end_hour": 23}
        ]
        
        day_shifts = []
        for s in shifts:
            record = db.query(models.ShiftRecord).filter_by(date_str=date_str, shift_type=s["name"]).first()
            start_dt_time = datetime.datetime.combine(d, datetime.time(s["start_hour"], 0))
            end_dt_time = datetime.datetime.combine(d, datetime.time(s["end_hour"], 59, 59))
            
            inc_query = db.query(models.Incident).filter(models.Incident.start_time >= start_dt_time, models.Incident.start_time <= end_dt_time).order_by(models.Incident.is_resolved.asc()).all()
            incs_data = [{"id": inc.id, "nvr": inc.nvr_name, "cam": inc.camera_name, "type": inc.incident_type, "notes": inc.notes, "is_resolved": inc.is_resolved, "resolved_by_id": inc.resolved_by_id} for inc in inc_query]
            
            day_shifts.append({
                "shift_name": s["name"], "time": s["time"], "checker_id": record.checker_id if record else None,
                "offline_count": len(inc_query), "incidents": incs_data
            })
            
        dashboard.append({"raw_date": date_str, "display_date": display_date, "shifts": day_shifts})
    return {"dashboard": dashboard, "staffs": staffs}

@router.post("/shift-records/")
def save_shift_checker(data: ShiftRecordCreate, db: Session = Depends(get_db)):
    record = db.query(models.ShiftRecord).filter_by(date_str=data.date_str, shift_type=data.shift_type).first()
    if record: record.checker_id = data.checker_id
    else: db.add(models.ShiftRecord(date_str=data.date_str, shift_type=data.shift_type, checker_id=data.checker_id))
    db.commit()
    return {"message": "Đã chốt người trực"}

@router.put("/incidents/{incident_id}")
def update_incident(incident_id: int, data: IncidentResolve, db: Session = Depends(get_db)):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    incident.is_resolved = data.is_resolved
    incident.notes = data.notes
    if data.resolved_by_id: incident.resolved_by_id = data.resolved_by_id
    db.commit()
    return {"message": "Cập nhật thành công"}

@router.delete("/incidents/{incident_id}")
def delete_incident(incident_id: int, db: Session = Depends(get_db)):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if incident: db.delete(incident); db.commit()
    return {"message": "Đã xóa sự cố"}

class BotConfigUpdate(BaseModel):
    bot_token: str
    group_id: str

@router.get("/bot-config/")
def get_bot_config(db: Session = Depends(get_db)):
    config = db.query(models.BotConfig).first()
    if not config:
        config = models.BotConfig(bot_token="", group_id=""); db.add(config); db.commit()
    return {"bot_token": config.bot_token, "group_id": config.group_id}

@router.put("/bot-config/")
def update_bot_config(data: BotConfigUpdate, db: Session = Depends(get_db)):
    config = db.query(models.BotConfig).first()
    if not config: config = models.BotConfig(); db.add(config)
    config.bot_token = data.bot_token; config.group_id = data.group_id; db.commit()
    return {"message": "Cập nhật cấu hình Bot thành công"}