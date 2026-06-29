from fastapi import FastAPI
import models
from database import engine, SessionLocal
from routers import web, api
import asyncio
import datetime
from services.dahua_api import check_nvr_status, get_nvr_hdd_info, check_manual_cameras, check_cameras_via_nvr

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Camera Monitor System")

app.include_router(web.router)
app.include_router(api.router)

async def auto_scan_nvrs_background():
    await asyncio.sleep(10)
    
    while True:
        print(f"\n[HỆ THỐNG] {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - Đang chạy luồng quét tự động Camera & NVR...")
        db = SessionLocal()
        try:
            nvrs = db.query(models.NVR).all()
            for nvr in nvrs:
                # 1. Ping Đầu ghi lấy trạng thái sống/chết và HDD
                nvr_status = await asyncio.to_thread(check_nvr_status, nvr.device_address, nvr.port, nvr.username, nvr.password)
                nvr.is_online = nvr_status["is_online"]
                
                hdd_info = await asyncio.to_thread(get_nvr_hdd_info, nvr.device_address, nvr.port, nvr.username, nvr.password)
                nvr.hdd_status = hdd_info["hdd_status"]
                nvr.hdd_capacity = hdd_info["hdd_capacity"]

                # 2. Lấy danh sách Camera đã add tay trong DB
                db_cams = db.query(models.Camera).filter(models.Camera.nvr_id == nvr.id).all()
                if not db_cams:
                    continue
                
                # 3. Phân loại Camera: LAN (Nội bộ) và WAN (Từ xa)
                local_cams = [c for c in db_cams if not c.is_remote]
                remote_cams = [c for c in db_cams if c.is_remote]
                
                scan_tasks = []
                # Luồng quét siêu tốc (Bắn IP trực tiếp)
                if local_cams:
                    cam_payloads_local = [{"id": c.id, "ip": c.ip_address, "port": c.port, "username": c.username, "password": c.password, "channel": c.channel_number} for c in local_cams]
                    scan_tasks.append(asyncio.to_thread(check_manual_cameras, cam_payloads_local))
                
                # Luồng quét an toàn (Mượn đường qua NVR)
                if remote_cams:
                    cam_payloads_remote = [{"id": c.id, "channel": c.channel_number} for c in remote_cams]
                    scan_tasks.append(asyncio.to_thread(check_cameras_via_nvr, nvr.device_address, nvr.port, nvr.username, nvr.password, cam_payloads_remote))
                
                # Tung 2 luồng quét chạy song song
                scan_results = []
                if scan_tasks:
                    results = await asyncio.gather(*scan_tasks)
                    for res_list in results:
                        scan_results.extend(res_list)
                
                # 4. Cập nhật DB và báo sự cố
                for res in scan_results:
                    for db_cam in db_cams:
                        if db_cam.id == res["id"]:
                            db_cam.status = res["status"]
                            
                            # Ghi nhận sự cố
                            if db_cam.status not in ["Online"] and not db_cam.is_special:
                                active_inc = db.query(models.Incident).filter(
                                    models.Incident.nvr_name == nvr.name,
                                    models.Incident.camera_name == db_cam.name,
                                    models.Incident.is_resolved == False
                                ).first()
                                
                                if not active_inc:
                                    new_inc = models.Incident(
                                        nvr_name=nvr.name, camera_name=db_cam.name,
                                        incident_type=db_cam.status, start_time=datetime.datetime.now()
                                    )
                                    db.add(new_inc)
                                else:
                                    if active_inc.incident_type != db_cam.status:
                                        active_inc.incident_type = db_cam.status
                            break

            db.commit()
            print("[HỆ THỐNG] -> Quét ngầm hoàn tất! Chờ 1 tiếng (3600 giây) nữa...")
        except Exception as e:
            print(f"[LỖI] Luồng quét ngầm: {e}")
        finally:
            db.close()
            
        await asyncio.sleep(3600) 

@app.on_event("startup")
async def startup_event():
    asyncio.create_task(auto_scan_nvrs_background())