from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from database import Base
import datetime

class NVR(Base):
    __tablename__ = "nvrs"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    add_method = Column(String)
    device_address = Column(String)
    site_ip = Column(String, nullable=True)
    port = Column(Integer)
    username = Column(String)
    password = Column(String)
    snmp_user = Column(String, nullable=True)
    snmp_auth = Column(String, nullable=True)
    snmp_priv = Column(String, nullable=True)
    is_online = Column(Boolean, default=False)
    hdd_status = Column(String)
    hdd_capacity = Column(String)
    last_check = Column(DateTime, default=datetime.datetime.utcnow)

    cameras = relationship("Camera", back_populates="nvr", cascade="all, delete-orphan")

class Camera(Base):
    __tablename__ = "cameras"
    id = Column(Integer, primary_key=True, index=True)
    nvr_id = Column(Integer, ForeignKey("nvrs.id"))
    channel_number = Column(Integer, default=1)
    name = Column(String)
    status = Column(String)
    
    ip_address = Column(String)
    port = Column(Integer)
    username = Column(String)
    password = Column(String)
    
    # ĐÁNH DẤU CAMERA TỪ XA HAY NỘI BỘ
    is_remote = Column(Boolean, default=False)
    is_special = Column(Boolean, default=False) 

    nvr = relationship("NVR", back_populates="cameras")

class ITStaff(Base):
    __tablename__ = "it_staffs"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    telegram_id = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)

class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True, index=True)
    nvr_name = Column(String)
    camera_name = Column(String)
    incident_type = Column(String) 
    start_time = Column(DateTime, default=datetime.datetime.now) 
    is_resolved = Column(Boolean, default=False) 
    notes = Column(String, default="")
    
    resolved_by_id = Column(Integer, ForeignKey("it_staffs.id"), nullable=True)
    resolved_by = relationship("ITStaff")

class ShiftRecord(Base):
    __tablename__ = "shift_records"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String) 
    shift_type = Column(String) 
    checker_id = Column(Integer, ForeignKey("it_staffs.id"))
    
    checker = relationship("ITStaff")

class BotConfig(Base):
    __tablename__ = "bot_configs"
    id = Column(Integer, primary_key=True, index=True)
    bot_token = Column(String, default="")
    group_id = Column(String, default="")