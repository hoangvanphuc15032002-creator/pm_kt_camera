import uvicorn

if __name__ == "__main__":
    # Cấu hình host="0.0.0.0" để có thể truy cập từ các máy khác trong mạng LAN
    # Cấu hình reload=True để server tự khởi động lại khi bạn sửa code
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)