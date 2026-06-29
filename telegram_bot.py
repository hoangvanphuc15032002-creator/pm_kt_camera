import requests
import asyncio
import datetime
import re
from database import SessionLocal
import models

def get_bot_credentials():
    """Lấy cấu hình Token và Group ID từ Database"""
    db = SessionLocal()
    try:
        config = db.query(models.BotConfig).first()
        if config and config.bot_token and config.group_id:
            return config.bot_token.strip(), config.group_id.strip()
        return None, None
    finally:
        db.close()

def send_message(chat_id, text, reply_markup=None):
    token, _ = get_bot_credentials()
    if not token: return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup: payload["reply_markup"] = reply_markup
    try: requests.post(url, json=payload, timeout=5)
    except: pass

def edit_message(chat_id, message_id, text, reply_markup=None):
    token, _ = get_bot_credentials()
    if not token: return
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"}
    if reply_markup: payload["reply_markup"] = reply_markup
    try: requests.post(url, json=payload, timeout=5)
    except: pass

def answer_callback(callback_query_id):
    token, _ = get_bot_credentials()
    if not token: return
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    try: requests.post(url, json={"callback_query_id": callback_query_id}, timeout=3)
    except: pass

# ----------------- CHỨC NĂNG 1: BÁO CÁO LỖI MỖI 1 TIẾNG -----------------
def send_hourly_alert_if_needed():
    token, group_id = get_bot_credentials()
    if not token or not group_id: return
        
    db = SessionLocal()
    alerts = []
    try:
        active_incidents = db.query(models.Incident).filter(models.Incident.is_resolved == False).all()
        if active_incidents:
            alerts.append(f"⚠️ <b>CẢNH BÁO: ĐANG CÓ {len(active_incidents)} CAMERA BỊ LỖI!</b>")
            for inc in active_incidents:
                alerts.append(f"▪️ [{inc.nvr_name}] {inc.camera_name} <i>({inc.incident_type})</i>")
        
        nvrs = db.query(models.NVR).all()
        hdd_alerts = []
        for nvr in nvrs:
            if "Lỗi" in nvr.hdd_status:
                hdd_alerts.append(f"▪️ Đầu thu {nvr.name}: {nvr.hdd_status}")
            else:
                match = re.search(r"Trống:\s*([\d\.]+)\s*GB", nvr.hdd_capacity)
                if match:
                    free_gb = float(match.group(1))
                    if free_gb < 200:
                        hdd_alerts.append(f"▪️ Đầu thu {nvr.name}: Chỉ còn trống <b>{free_gb} GB</b>")
                        
        if hdd_alerts:
            alerts.append(f"\n💾 <b>CẢNH BÁO Ổ CỨNG:</b>")
            alerts.extend(hdd_alerts)
            
        if alerts:
            text = "\n".join(alerts)
            send_message(group_id, text)
    finally:
        db.close()

# ----------------- CHỨC NĂNG 2: NHẮC CA TRỰC 7H15 VÀ 14H15 -----------------
def send_daily_shift_prompt(shift_name):
    token, group_id = get_bot_credentials()
    if not token or not group_id: return
    
    markup = {
        "inline_keyboard": [
            [{"text": f"🧑‍💻 Bắt đầu trực ({shift_name})", "callback_data": "start_shift"}]
        ]
    }
    send_message(group_id, f"🔔 <b>THÔNG BÁO TRỰC CA {shift_name.upper()}</b>\n\nĐã đến giờ vào ca. Anh em IT ai trực hôm nay thì bấm nút bên dưới để nhận ca nhé!", markup)

last_daily_prompt_time = None
async def bot_scheduler_background():
    global last_daily_prompt_time
    while True:
        now = datetime.datetime.now()
        current_time_str = f"{now.hour:02d}:{now.minute:02d}"
        
        if last_daily_prompt_time != current_time_str:
            if current_time_str == "07:15":
                await asyncio.to_thread(send_daily_shift_prompt, "Sáng")
                last_daily_prompt_time = current_time_str
            elif current_time_str == "14:15":
                await asyncio.to_thread(send_daily_shift_prompt, "Chiều")
                last_daily_prompt_time = current_time_str
                
        await asyncio.sleep(30) 

# ----------------- CHỨC NĂNG 3: NHẬN DIỆN NGƯỜI DÙNG & XỬ LÝ NÚT BẤM -----------------
def handle_callback_query(callback_query):
    chat_id = callback_query['message']['chat']['id']
    message_id = callback_query['message']['message_id']
    data = callback_query['data']
    telegram_user_id = str(callback_query['from']['id'])
    
    answer_callback(callback_query['id'])

    db = SessionLocal()
    try:
        # TÌM TÊN NHÂN VIÊN TƯƠNG ỨNG VỚI TELEGRAM ID
        staff = db.query(models.ITStaff).filter(models.ITStaff.telegram_id == telegram_user_id).first()
        if not staff:
            # Gửi thông báo bắt cập nhật ID vào Web
            text = f"🚫 <b>TỪ CHỐI TRUY CẬP</b>\n\nTài khoản Telegram của bạn chưa được liên kết với hệ thống phần mềm.\n\n👉 <b>ID Telegram của bạn là:</b> <code>{telegram_user_id}</code>\n\nHãy copy mã ID trên và nhờ Quản trị viên nhập vào ô <b>Telegram ID</b> ở phần Quản lý Nhân sự trên Website nhé!"
            send_message(chat_id, text)
            return

        user_name = staff.name

        if data == "start_shift":
            markup = {
                "inline_keyboard": [
                    [{"text": "📷 Kiểm tra Camera", "callback_data": "check_cam"}],
                    [{"text": "💾 Kiểm tra Ổ cứng", "callback_data": "check_hdd"}],
                    [{"text": "✅ Hoàn thành ca trực (Chốt ca)", "callback_data": "end_shift"}]
                ]
            }
            text = f"👨‍🔧 Kỹ thuật viên <b>{user_name}</b> đã nhận ca trực!\n\nHãy bấm các nút bên dưới để tiến hành kiểm tra hệ thống:"
            edit_message(chat_id, message_id, text, markup)
        
        elif data == "check_cam":
            offline_cams = db.query(models.Camera).filter(models.Camera.status != "Online", models.Camera.is_special == False).all()
            if not offline_cams:
                text = f"✅ <b>{user_name}</b> vừa kiểm tra Camera:\nTuyệt vời! Toàn bộ Camera đang Online ổn định."
            else:
                text = f"⚠️ <b>{user_name}</b> vừa kiểm tra Camera, phát hiện <b>{len(offline_cams)} thiết bị đang lỗi:</b>\n\n"
                for c in offline_cams:
                    nvr_name = c.nvr.name if c.nvr else "N/A"
                    text += f"▪️ [{nvr_name}] CH{c.channel_number}: {c.name} ({c.status})\n"
            send_message(chat_id, text)

        elif data == "check_hdd":
            nvrs = db.query(models.NVR).all()
            text = f"💾 <b>{user_name}</b> vừa kiểm tra Ổ cứng NVR:\n\n"
            for nvr in nvrs:
                text += f"▪️ <b>{nvr.name}</b>: {nvr.hdd_status} - {nvr.hdd_capacity}\n"
            send_message(chat_id, text)

        elif data == "end_shift":
            text = f"✅ Kỹ thuật viên <b>{user_name}</b> đã kiểm tra và hoàn thành ca trực. Cảm ơn bạn!\n<i>(Menu tương tác đã được đóng lại)</i>"
            edit_message(chat_id, message_id, text)
            
    finally:
        db.close()

# ----------------- LUỒNG LẮNG NGHE TÍN HIỆU TỪ TELEGRAM -----------------
async def poll_telegram_updates():
    offset = 0
    while True:
        token, _ = get_bot_credentials()
        if not token:
            await asyncio.sleep(60) # Chờ người dùng cấu hình web
            continue
            
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates?offset={offset}&timeout=20"
            res = await asyncio.to_thread(requests.get, url, timeout=25)
            if res.status_code == 200:
                data = res.json()
                for item in data.get('result', []):
                    offset = item['update_id'] + 1
                    
                    if 'message' in item and 'text' in item['message']:
                        print(f"[TELEGRAM] Nhóm: {item['message']['chat']['id']} | Người gửi: {item['message']['from']['id']}")
                        
                    if 'callback_query' in item:
                        await asyncio.to_thread(handle_callback_query, item['callback_query'])
        except Exception:
            pass
        await asyncio.sleep(1)

# ... (Giữ nguyên các hàm gửi tin nhắn send_message, edit_message, v.v...)

# ----------------- HÀM NHẬN CA BẤT KỲ LÚC NÀO -----------------
def handle_nhan_ca_command(chat_id, user_id, user_name):
    db = SessionLocal()
    try:
        staff = db.query(models.ITStaff).filter(models.ITStaff.telegram_id == str(user_id)).first()
        if not staff:
            send_message(chat_id, f"🚫 Bạn chưa được liên kết tài khoản. ID Telegram: <code>{user_id}</code>")
            return

        # Xác định ca dựa trên giờ hiện tại
        now = datetime.datetime.now()
        shift_name = "Sáng" if now.hour < 14 else "Chiều"
        date_str = now.strftime("%Y-%m-%d")
        
        # Lưu vào DB
        record = db.query(models.ShiftRecord).filter_by(date_str=date_str, shift_type=shift_name).first()
        if record:
            record.checker_id = staff.id
        else:
            new_record = models.ShiftRecord(date_str=date_str, shift_type=shift_name, checker_id=staff.id)
            db.add(new_record)
        db.commit()
        
        # Gửi menu điều khiển sau khi nhận ca
        markup = {
            "inline_keyboard": [
                [{"text": "📷 Kiểm tra Camera", "callback_data": "check_cam"}],
                [{"text": "💾 Kiểm tra Ổ cứng", "callback_data": "check_hdd"}],
                [{"text": "✅ Hoàn thành ca trực", "callback_data": "end_shift"}]
            ]
        }
        send_message(chat_id, f"✅ <b>{staff.name}</b> đã nhận ca trực <b>{shift_name}</b> thành công!", markup)
    finally:
        db.close()

# ----------------- CẬP NHẬT POLL UPDATES ĐỂ NHẬN LỆNH /nhanca -----------------
async def poll_telegram_updates():
    offset = 0
    while True:
        token, _ = get_bot_credentials()
        if not token:
            await asyncio.sleep(60); continue
            
        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates?offset={offset}&timeout=20"
            res = await asyncio.to_thread(requests.get, url, timeout=25)
            if res.status_code == 200:
                data = res.json()
                for item in data.get('result', []):
                    offset = item['update_id'] + 1
                    
                    if 'message' in item and 'text' in item['message']:
                        text = item['message']['text']
                        if text.startswith('/nhanca'):
                            await asyncio.to_thread(handle_nhan_ca_command, item['message']['chat']['id'], item['message']['from']['id'], item['message']['from'].get('first_name'))
                        
                    if 'callback_query' in item:
                        await asyncio.to_thread(handle_callback_query, item['callback_query'])
        except Exception:
            pass
        await asyncio.sleep(1)