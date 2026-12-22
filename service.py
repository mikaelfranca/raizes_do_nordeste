from datetime import datetime, timezone
import hashlib
import json
import uuid
from .database import connect
from .domain import totals, payment_mock

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def event(db, correlation, unit, name):
    db.execute("INSERT INTO events(correlation,unit,event,created) VALUES (?,?,?,?)",
               (correlation, unit, name, now()))

def read_order(row):
    result = dict(row)
    result["items"] = json.loads(result["items"])
    return result

def checkout(path, payload, correlation, scenario):
    body = payload.model_dump(mode="json")
    key = body.pop("key")
    body["items"] = sorted(body["items"], key=lambda item: item["product_id"])
    signature = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT * FROM requests WHERE key=?", (key,)).fetchone()
        if previous:
            if previous["signature"] != signature:
                event(db, correlation, body["unit"], "CHAVE_CONFLITANTE")
                return 409, {"code":"CHAVE_CONFLITANTE", "message":"Chave já usada com dados diferentes."}
            event(db, correlation, body["unit"], "REENVIO_IDEMPOTENTE")
            return previous["http_status"], json.loads(previous["result"])

        def finish(status, code, message, order=None):
            result = {"code":code, "message":message}
            if order:
                result["order"] = order
            db.execute("INSERT INTO requests VALUES (?,?,?,?)", (key, signature, json.dumps(result), status))
            event(db, correlation, body["unit"], code)
            return status, result

        unit = body["unit"]
        if unit != "F01":
            return finish(400,"UNIDADE_INVALIDA","Unidade inválida.")
        if bool(body["member"]) != body["consent"]:
            return finish(400,"ADESAO_NAO_AUTORIZADA","A adesão à fidelidade precisa ser autorizada.")
        items = []
        subtotal = 0
        for item in body["items"]:
            row = db.execute("""SELECT p.*,s.quantity FROM products p JOIN stock s ON s.product=p.id
                         WHERE p.id=? AND s.unit=?""",(item["product_id"],unit)).fetchone()
            if not row:
                return finish(400,"PRODUTO_INVALIDO","Produto não encontrado.")
            qty = item["quantity"]
            if qty > row["quantity"]:
                return finish(409,"ESTOQUE_INSUFICIENTE",f"Quantidade indisponível: {row['name']}.")
            items.append({"product_id":row["id"],"name":row["name"],"quantity":qty,"price":row["price"]})
            subtotal += row["price"] * qty

        state = payment_mock(scenario)
        if state == "RECUSADO":
            return finish(402,"RECUSADO","Pagamento recusado. Tente novamente. Nenhuma cobrança efetuada.")
        if state == "TIMEOUT":
            return finish(503,"TIMEOUT","Pagamento indisponível. Não houve cobrança; tente novamente.")

        money = totals(subtotal)
        points = 20 * sum(i["quantity"] for i in items) if body["consent"] else 0
        order_id = str(uuid.uuid4())
        for item in items:
            db.execute("UPDATE stock SET quantity=quantity-? WHERE unit=? AND product=?",
                       (item["quantity"],unit,item["product_id"]))
        if points:
            db.execute("""INSERT INTO loyalty VALUES (?,?) ON CONFLICT(member)
                       DO UPDATE SET points=points+excluded.points""",(body["member"],points))
        db.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (order_id,unit,body["channel"],json.dumps(items,ensure_ascii=False),
                    money["subtotal"],money["discount"],money["total"],points,"CONFIRMADO",now()))
        order = read_order(db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone())
        return finish(201,"CONFIRMADO","Pedido confirmado com sucesso!",order)
