from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4
import os
import secrets
import time
from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator, ConfigDict
from .database import init_db, connect
from .service import checkout, read_order, event

ROOT = Path(__file__).resolve().parent.parent

class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: int = Field(gt=0, strict=True)
    quantity: int = Field(gt=0, le=50, strict=True)

class OrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: UUID
    unit: str = Field(default="F01", min_length=3,max_length=3)
    channel: Literal["APP","TOTEM","BALCAO","PICKUP","WEB"]
    items: list[Item] = Field(min_length=1, max_length=20)
    consent: bool = False
    member: UUID | None = None

    @model_validator(mode="after")
    def unique_items(self):
        if len({i.product_id for i in self.items}) != len(self.items):
            raise ValueError("Produtos repetidos; consolide as quantidades.")
        return self

class LoginInput(BaseModel):
    username: str
    password: str = Field(max_length=100)

class PaymentSettings(BaseModel):
    scenario: Literal["APROVADO","RECUSADO","TIMEOUT"]

def create_app(db_path: Path | str | None = None):
    path = Path(db_path or os.getenv("RAIZES_DB", ROOT / "data" / "raizes.db"))
    init_db(path)
    api = FastAPI(title="Raízes do Nordeste")
    sessions = {}
    demo_password = os.getenv("RAIZES_DEMO_PASSWORD", "4392024")
    demo_username = "Mikael Silva de Lima França"
    payment_scenario = "APROVADO"
    api.mount("/static", StaticFiles(directory=ROOT/"static"),name="static")

    @api.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.correlation = str(uuid4())
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = request.state.correlation
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return response

    @api.get("/", include_in_schema=False)
    def index():
        return FileResponse(ROOT/"static"/"index.html")

    @api.get("/admin", include_in_schema=False)
    def admin():
        return FileResponse(ROOT/"static"/"admin.html")

    @api.get("/api/health")
    def health():
        with connect(path) as db:
            db.execute("SELECT 1")
        return {"status":"ok","payment":"mock"}

    @api.get("/api/units")
    def units():
        with connect(path) as db:
            return [dict(r) for r in db.execute("SELECT * FROM units WHERE id='F01' ORDER BY id")]

    @api.get("/api/products")
    def menu(unit: str = "F01"):
        with connect(path) as db:
            if unit != "F01":
                raise HTTPException(404,"Unidade não encontrada.")
            return [dict(r) for r in db.execute("""SELECT p.*, s.quantity AS stock
                FROM products p JOIN stock s ON s.product=p.id WHERE s.unit=? ORDER BY p.id""",(unit,))]

    @api.post("/api/orders",status_code=201)
    def order(payload: OrderInput, request: Request):
        status, result = checkout(path, payload, request.state.correlation, payment_scenario)
        return JSONResponse(result,status_code=status)

    @api.get("/api/orders/{order_id}")
    def order_status(order_id: UUID):
        with connect(path) as db:
            row=db.execute("SELECT * FROM orders WHERE id=?", (str(order_id),)).fetchone()
            if not row:
                raise HTTPException(404,"Pedido não encontrado.")
            return read_order(row)

    @api.get("/api/loyalty/{member}")
    def loyalty(member: UUID):
        with connect(path) as db:
            row=db.execute("SELECT points FROM loyalty WHERE member=?", (str(member),)).fetchone()
            return {"points":row["points"] if row else 0}

    @api.delete("/api/loyalty/{member}")
    def revoke(member: UUID):
        with connect(path) as db:
            db.execute("DELETE FROM loyalty WHERE member=?", (str(member),))
        return {"message":"Adesão local removida e saldo excluído."}

    def current_unit(authorization):
        token=(authorization or "").removeprefix("Bearer ")
        entry=sessions.get(token)
        if not entry or entry[1] <= time.monotonic():
            sessions.pop(token,None)
            raise HTTPException(401,"Sessão inválida ou expirada.")
        return entry[0]

    @api.post("/api/operator/login")
    def login(payload: LoginInput, request: Request):
        with connect(path) as db:
            valid=(payload.username.strip().casefold() == demo_username.casefold()
                   and secrets.compare_digest(payload.password.encode(),demo_password.encode()))
            event(db,request.state.correlation,"F01","LOGIN_OK" if valid else "LOGIN_INVALIDO")
        if not valid:
            raise HTTPException(401,"Credenciais inválidas.")
        token=secrets.token_urlsafe(32)
        sessions[token]=("F01",time.monotonic()+1800)
        return {"token":token,"username":demo_username}

    @api.post("/api/operator/logout")
    def logout(authorization: str | None = Header(default=None)):
        sessions.pop((authorization or "").removeprefix("Bearer "),None)
        return {"message":"Sessão encerrada."}

    @api.get("/api/operator/payment")
    def get_payment(authorization: str | None = Header(default=None)):
        current_unit(authorization)
        return {"scenario":payment_scenario}

    @api.put("/api/operator/payment")
    def set_payment(payload: PaymentSettings, request: Request, authorization: str | None = Header(default=None)):
        nonlocal payment_scenario
        current_unit(authorization)
        payment_scenario = payload.scenario
        with connect(path) as db:
            event(db,request.state.correlation,"F01","PAGAMENTO_" + payment_scenario)
        return {"scenario":payment_scenario}

    @api.get("/api/operator/orders")
    def operator_orders(authorization: str | None = Header(default=None)):
        unit=current_unit(authorization)
        with connect(path) as db:
            return [read_order(r) for r in db.execute("SELECT * FROM orders WHERE unit=? ORDER BY created DESC LIMIT 100",(unit,))]

    @api.post("/api/operator/orders/{order_id}/pickup")
    def pickup(order_id: UUID, request: Request, authorization: str | None = Header(default=None)):
        unit=current_unit(authorization)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM orders WHERE id=? AND unit=?", (str(order_id),unit)).fetchone()
            if not row:
                raise HTTPException(404,"Pedido não encontrado nesta unidade.")
            if row["status"]!="CONFIRMADO":
                raise HTTPException(409,"Retirada já registrada.")
            db.execute("UPDATE orders SET status='RETIRADO' WHERE id=?", (str(order_id),))
            event(db,request.state.correlation,unit,"RETIRADO")
            return {"message":"Retirada registrada."}

    return api

app=create_app()
