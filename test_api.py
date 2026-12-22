import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.main import create_app
from app.database import connect
from app.domain import totals, payment_mock

class APIQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.db"
        self.app=create_app(self.path)
        self.client=TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def make_order(self, **changes):
        data={"key":str(uuid4()),"unit":"F01","channel":"WEB","items":[{"product_id":1,"quantity":1}],"consent":False,"member":None}
        data.update(changes)
        return data

    def post(self, data=None): return self.client.post("/api/orders",json=data or self.make_order())
    def stock(self, unit="F01",product=1):
        return next(p["stock"] for p in self.client.get("/api/products",params={"unit":unit}).json() if p["id"]==product)
    def token(self):
        import os
        return self.client.post("/api/operator/login",json={"username":"Mikael Silva de Lima França","password":os.getenv("RAIZES_DEMO_PASSWORD","4392024")}).json()["token"]
    def auth(self): return {"Authorization":"Bearer "+self.token()}
    def set_payment(self,scenario):
        return self.client.put("/api/operator/payment",json={"scenario":scenario},headers=self.auth())

    def test_ct01_app_pedido_e_estoque(self):
        before=self.stock()
        r=self.post(self.make_order(channel="APP"))
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.stock(),before-1)
        self.assertEqual(r.json()["order"]["total"],3290)
        self.assertEqual(self.client.get("/api/orders/"+r.json()["order"]["id"]).status_code,200)

    def test_ct02_totem_quantidade_zero(self):
        before=self.stock()
        self.assertEqual(self.post(self.make_order(channel="TOTEM",items=[{"product_id":1,"quantity":0}])).status_code,422)
        self.assertEqual(self.stock(),before)

    def test_ct03_balcao_estoque_insuficiente(self):
        before=self.stock()
        r=self.post(self.make_order(channel="BALCAO",items=[{"product_id":1,"quantity":before+1}]))
        self.assertEqual(r.status_code,409)
        self.assertEqual(r.json()["code"],"ESTOQUE_INSUFICIENTE")
        self.assertEqual(self.stock(),before)

    def test_ct04_web_pagamento_recusado(self):
        before=self.stock()
        self.assertEqual(self.set_payment("RECUSADO").status_code,200)
        r=self.post()
        self.assertEqual(r.status_code,402)
        self.assertEqual(self.stock(),before)
        self.assertNotIn("order",r.json())

    def test_ct05_pickup_timeout_e_correlacao(self):
        before=self.stock()
        self.assertEqual(self.set_payment("TIMEOUT").status_code,200)
        r=self.post(self.make_order(channel="PICKUP"))
        self.assertEqual(r.status_code,503)
        self.assertEqual(self.stock(),before)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT event FROM events WHERE correlation=?",(r.headers["X-Correlation-ID"],)).fetchone()["event"],"TIMEOUT")

    def test_ct06_fidelidade_apos_pagamento(self):
        member=str(uuid4())
        r=self.post(self.make_order(consent=True,member=member))
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.client.get("/api/loyalty/"+member).json()["points"],20)

    def test_ct07_adesao_nao_autorizada(self):
        member=str(uuid4())
        self.assertEqual(self.post(self.make_order(member=member)).status_code,400)
        self.assertEqual(self.client.get("/api/loyalty/"+member).json()["points"],0)

    def test_ct08_idempotencia(self):
        before=self.stock()
        member=str(uuid4())
        payload=self.make_order(consent=True,member=member)
        a,b=self.post(payload),self.post(payload)
        self.assertEqual(a.json(),b.json())
        self.assertEqual(self.stock(),before-1)
        self.assertEqual(self.client.get("/api/loyalty/"+member).json()["points"],20)

    def test_ct09_acesso_admin_protegido(self):
        self.assertEqual(self.client.get("/api/operator/orders").status_code,401)
        self.assertEqual(self.client.get("/api/operator/payment").status_code,401)
        self.assertEqual(self.client.put("/api/operator/payment",json={"scenario":"RECUSADO"}).status_code,401)
        self.assertEqual(self.client.get("/api/operator/payment",headers=self.auth()).json()["scenario"],"APROVADO")

    def test_ct10_canal_e_unidade_invalidos(self):
        self.assertEqual(self.post(self.make_order(channel="INVALIDO")).status_code,422)
        self.assertEqual(self.post(self.make_order(unit="F99")).status_code,400)

    def test_ct11_multicanal_restaurante_unico(self):
        before=self.stock()
        self.assertEqual(self.client.get("/api/units").json(),[{"id":"F01","name":"Raízes do Nordeste"}])
        self.assertEqual(self.client.get("/api/products?unit=F02").status_code,404)
        for channel in ["APP","TOTEM","BALCAO","PICKUP","WEB"]:
            self.assertEqual(self.post(self.make_order(channel=channel)).status_code,201)
        self.assertEqual(self.stock(),before-5)

    def test_ct12_chave_conflitante(self):
        payload=self.make_order();before=self.stock()
        self.assertEqual(self.post(payload).status_code,201)
        payload["items"][0]["quantity"]=2
        self.assertEqual(self.post(payload).status_code,409)
        self.assertEqual(self.stock(),before-1)

    def test_ct15_reenvios_concorrentes(self):
        payload=self.make_order();before=self.stock()
        def send(_):
            with TestClient(self.app) as client:
                return client.post("/api/orders",json=payload).json()["order"]["id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids=list(pool.map(send,range(100)))
        self.assertEqual(len(set(ids)),1)
        self.assertEqual(self.stock(),before-1)

    def test_promocao_calculada_no_servidor(self):
        r=self.post(self.make_order(items=[{"product_id":2,"quantity":3}]))
        self.assertEqual(r.status_code,201)
        order=r.json()["order"]
        self.assertEqual((order["subtotal"],order["discount"],order["total"]),(13470,1347,12123))

    def test_retirada_unica(self):
        id=self.post().json()["order"]["id"]; headers=self.auth()
        route=f"/api/operator/orders/{id}/pickup"
        self.assertEqual(self.client.post(route,headers=headers).status_code,200)
        self.assertEqual(self.client.post(route,headers=headers).status_code,409)
        self.assertEqual(self.client.get("/api/orders/"+id).json()["status"],"RETIRADO")

    def test_login_invalido_logout(self):
        self.assertEqual(self.client.post("/api/operator/login",json={"username":"Mikael Silva de Lima França","password":"errada"}).status_code,401)
        headers=self.auth()
        self.assertEqual(self.client.post("/api/operator/logout",headers=headers).status_code,200)
        self.assertEqual(self.client.get("/api/operator/orders",headers=headers).status_code,401)

    def test_revogacao_fidelidade(self):
        member=str(uuid4())
        self.post(self.make_order(consent=True,member=member))
        self.assertEqual(self.client.delete("/api/loyalty/"+member).status_code,200)
        self.assertEqual(self.client.get("/api/loyalty/"+member).json()["points"],0)

    def test_pagamento_nao_recebe_dados_de_cartao(self):
        self.assertEqual(self.post(self.make_order(card="ficticio")).status_code,422)

    def test_pagamento_nao_pode_ser_configurado_pelo_cliente(self):
        self.assertEqual(self.post(self.make_order(payment="RECUSADO")).status_code,422)
        self.assertEqual(self.set_payment("RECUSADO").status_code,200)
        self.assertEqual(self.post().status_code,402)
        self.assertEqual(self.set_payment("APROVADO").status_code,200)
        self.assertEqual(self.post().status_code,201)

    def test_paginas_web(self):
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/admin").status_code,200)
        self.assertNotIn('id="payment"',self.client.get("/").text)
        self.assertNotIn('id="channel"',self.client.get("/").text)
        self.assertIn('value="4392024"',self.client.get("/admin").text)

    def test_regras_unitarias(self):
        self.assertEqual(totals(9999)["discount"],0)
        self.assertEqual(totals(10000)["total"],9000)
        self.assertEqual(payment_mock("TIMEOUT"),"TIMEOUT")

    def test_sem_venda_acima_do_estoque_concorrente(self):
        count=self.stock()
        def send(_):
            with TestClient(self.app) as client:
                return client.post("/api/orders",json=self.make_order()).status_code
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes=list(pool.map(send,range(count+4)))
        self.assertEqual(codes.count(201),count)
        self.assertEqual(codes.count(409),4)
        self.assertEqual(self.stock(),0)

if __name__=="__main__": unittest.main()
