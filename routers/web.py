from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from database import get_db
import models

router = APIRouter(tags=["Web UI"])
templates = Jinja2Templates(directory="templates")

@router.get("/")
def read_dashboard(request: Request, db: Session = Depends(get_db)):
    nvrs = db.query(models.NVR).order_by(models.NVR.id).all()
    return templates.TemplateResponse(
        request=request, 
        name="index.html", 
        context={"nvrs": nvrs}
    )

@router.get("/incidents-page")
def read_incidents(request: Request):
    return templates.TemplateResponse(
        request=request, 
        name="incidents.html"
    )

@router.get("/staff")
def read_staff(request: Request):
    return templates.TemplateResponse(
        request=request, 
        name="staff.html"
    )

@router.get("/nvr/{nvr_id}/live")
def live_view_nvr(request: Request, nvr_id: int, db: Session = Depends(get_db)):
    nvr = db.query(models.NVR).filter(models.NVR.id == nvr_id).first()
    if not nvr:
        raise HTTPException(status_code=404, detail="Không tìm thấy NVR")
    return templates.TemplateResponse(
        request=request, 
        name="live_nvr.html", 
        context={"nvr": nvr}
    )