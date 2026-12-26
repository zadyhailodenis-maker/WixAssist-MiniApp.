"""WixAssist Mini App API — aiohttp + SQLite + Telegram Stars invoices."""
import hashlib,hmac,json,os,sqlite3,time
from contextlib import contextmanager
from urllib.parse import parse_qsl
import aiohttp
from aiohttp import web

BOT_TOKEN=os.environ["BOT_TOKEN"]
DB_PATH=os.getenv("DB_PATH","bot.db")
ORIGIN=os.getenv("MINIAPP_ORIGIN","")
PORT=int(os.getenv("PORT","8080"))
DAY=86400
SHOP=[
 {"id":"themes","icon":"🎨","title":"Набор тем","desc":"Дополнительные цветовые схемы","price":150},
 {"id":"templates","icon":"🧩","title":"Шаблоны","desc":"Готовые заготовки для проектов","price":300},
 {"id":"priority","icon":"⚡","title":"Приоритет","desc":"Быстрая очередь запросов","price":450},
 {"id":"badge","icon":"🏅","title":"Значок профиля","desc":"Особая отметка рядом с именем","price":100},
]
PLANS=[
 {"id":"7","title":"7 дней","note":"Неделя Premium","days":7,"price":50},
 {"id":"30","title":"30 дней","note":"Месячный доступ","days":30,"price":150},
 {"id":"90","title":"90 дней","note":"Выгодный вариант","days":90,"price":400,"best":True},
 {"id":"365","title":"365 дней","note":"Годовой доступ","days":365,"price":1200},
 {"id":"life","title":"Навсегда","note":"Пожизненный Premium","days":0,"price":2500},
]
PERKS=["Все Premium-команды","Расширенные возможности Wix Assistant","Доступ ко всем функциям подписки"]
SCHEMA="""
CREATE TABLE IF NOT EXISTS ma_users(user_id INTEGER PRIMARY KEY,name TEXT,username TEXT,balance INTEGER NOT NULL DEFAULT 0,premium_until INTEGER NOT NULL DEFAULT 0,notify INTEGER NOT NULL DEFAULT 1,haptics INTEGER NOT NULL DEFAULT 1,last_bonus INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ma_purchases(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,item TEXT NOT NULL,price INTEGER NOT NULL,ts INTEGER NOT NULL,UNIQUE(user_id,item));
CREATE TABLE IF NOT EXISTS ma_notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,text TEXT NOT NULL,ts INTEGER NOT NULL,read INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ma_payments(charge_id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,payload TEXT NOT NULL,stars INTEGER NOT NULL,ts INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS ma_n_user ON ma_notifications(user_id,ts);
"""
@contextmanager
def db():
 c=sqlite3.connect(DB_PATH,timeout=15,isolation_level=None);c.row_factory=sqlite3.Row;c.execute("PRAGMA journal_mode=WAL")
 try: yield c
 finally: c.close()
def init_db():
 with db() as c:c.executescript(SCHEMA)
def verify(data):
 try:
  p=dict(parse_qsl(data,keep_blank_values=True));got=p.pop("hash",None)
  if not got:return None
  check="\n".join(f"{k}={v}" for k,v in sorted(p.items()))
  secret=hmac.new(b"WebAppData",BOT_TOKEN.encode(),hashlib.sha256).digest()
  if not hmac.compare_digest(hmac.new(secret,check.encode(),hashlib.sha256).hexdigest(),got):return None
  auth_date=int(p.get("auth_date","0"))
  if auth_date<=0 or time.time()-auth_date>DAY:return None
  user=json.loads(p["user"])
  return user if isinstance(user,dict) and user.get("id") else None
 except (ValueError,TypeError,KeyError,json.JSONDecodeError):return None
def push(c,uid,title,msg):
 c.execute("INSERT INTO ma_notifications(user_id,title,text,ts) VALUES(?,?,?,?)",(uid,title,msg,int(time.time())))
def state(c,tg):
 uid,now=tg["id"],int(time.time());name=(" ".join(x for x in [tg.get("first_name"),tg.get("last_name")] if x)).strip() or "Пользователь"
 c.execute("INSERT OR IGNORE INTO ma_users(user_id,name,username,created) VALUES(?,?,?,?)",(uid,name,tg.get("username"),now))
 c.execute("UPDATE ma_users SET name=?,username=? WHERE user_id=?",(name,tg.get("username"),uid))
 u=c.execute("SELECT * FROM ma_users WHERE user_id=?",(uid,)).fetchone()
 owned=[r["item"] for r in c.execute("SELECT item FROM ma_purchases WHERE user_id=?",(uid,))]
 unread=c.execute("SELECT COUNT(*) FROM ma_notifications WHERE user_id=? AND read=0",(uid,)).fetchone()[0]
 count=c.execute("SELECT COUNT(*) FROM ma_payments WHERE user_id=?",(uid,)).fetchone()[0]
 return {"user":{"id":uid,"name":name,"username":tg.get("username"),"photo":tg.get("photo_url")},"premium_until":u["premium_until"],"premium_active":u["premium_until"]>now,"created":u["created"],"owned":owned,"unread":unread,"purchases_count":count,"settings":{"notify":bool(u["notify"]),"haptics":bool(u["haptics"])},"shop":SHOP,"plans":PLANS,"perks":PERKS}
def err(msg,status=400):return web.json_response({"error":msg},status=status)
@web.middleware
async def middleware(req,handler):
 origin=req.headers.get("Origin","");cors={"Access-Control-Allow-Origin":ORIGIN or origin or "*","Access-Control-Allow-Headers":"Authorization, Content-Type, X-Bot-Token","Access-Control-Allow-Methods":"GET, POST, OPTIONS","Vary":"Origin"}
 if req.method=="OPTIONS":return web.Response(status=204,headers=cors)
 if req.path=="/internal/payment-confirm":
  if not hmac.compare_digest(req.headers.get("X-Bot-Token",""),BOT_TOKEN):return web.json_response({"error":"forbidden"},status=403,headers=cors)
 elif req.path!="/health":
  auth=req.headers.get("Authorization","");tg=verify(auth[4:]) if auth.startswith("tma ") else None
  if not tg:return web.json_response({"error":"Сессия Telegram недействительна. Откройте приложение заново."},status=401,headers=cors)
  req["tg"]=tg
 try:resp=await handler(req)
 except web.HTTPException as e:resp=err(e.reason,e.status)
 resp.headers.update(cors);return resp
async def body(req):
 try:return await req.json()
 except Exception:return {}
async def health(_):return web.json_response({"ok":True,"app":"WixAssist"})
async def me(req):
 with db() as c:return web.json_response(state(c,req["tg"]))
async def create_invoice(req):
 d=await body(req);kind,item_id=d.get("kind"),str(d.get("id",""))
 if kind=="premium":
  item=next((x for x in PLANS if x["id"]==item_id),None)
  if not item:return err("Тариф не найден",404)
  payload=f"sub:{item_id}";title=f"Wix Assistant Premium — {item['title']}";desc=f"Premium-доступ Wix Assistant: {item['title']}."
 elif kind=="shop":
  item=next((x for x in SHOP if x["id"]==item_id),None)
  if not item:return err("Товар не найден",404)
  payload=f"shop:{item_id}";title=f"WixAssist — {item['title']}";desc=f"Цифровой товар WixAssist: {item['title']}."
 else:return err("Неизвестный тип покупки")
 invoice={"title":title[:32],"description":desc[:255],"payload":payload,"provider_token":"","currency":"XTR","prices":[{"label":item["title"][:32],"amount":int(item["price"])}],"start_parameter":"wixassist"}
 try:
  timeout=aiohttp.ClientTimeout(total=12)
  async with aiohttp.ClientSession(timeout=timeout) as session:
   async with session.post(f"https://api.telegram.org/bot{BOT_TOKEN}/createInvoiceLink",json=invoice) as response:result=await response.json(content_type=None)
  if not result.get("ok") or not result.get("result"):return err(result.get("description","Не удалось создать счёт Telegram"),502)
  return web.json_response({"invoice_link":result["result"],"payload":payload})
 except Exception:return err("Не удалось связаться с Telegram Payments",502)
async def payment_confirm(req):
 d=await body(req)
 try:uid,stars=int(d["user_id"]),int(d["stars"]);payload=str(d["payload"]);charge=str(d["charge_id"])
 except (KeyError,TypeError,ValueError):return err("invalid payment data")
 if stars<=0 or not charge:return err("invalid payment")
 with db() as c:
  c.execute("BEGIN IMMEDIATE")
  if c.execute("SELECT 1 FROM ma_payments WHERE charge_id=?",(charge,)).fetchone():c.execute("COMMIT");return web.json_response({"ok":True,"duplicate":True})
  c.execute("INSERT OR IGNORE INTO ma_users(user_id,name,created) VALUES(?,?,?)",(uid,"Пользователь",int(time.time())))
  if payload.startswith("sub:"):
   plan=next((x for x in PLANS if x["id"]==payload[4:]),None)
   if not plan:c.execute("ROLLBACK");return err("unknown plan")
   until=int(d.get("premium_until") or 0);c.execute("UPDATE ma_users SET premium_until=MAX(premium_until,?) WHERE user_id=?",(until,uid))
   push(c,uid,"Premium активирован",f"Оплата подтверждена: {plan['title']} за {stars} ⭐.")
  elif payload.startswith("shop:"):
   item=next((x for x in SHOP if x["id"]==payload[5:]),None)
   if not item:c.execute("ROLLBACK");return err("unknown item")
   c.execute("INSERT OR IGNORE INTO ma_purchases(user_id,item,price,ts) VALUES(?,?,?,?)",(uid,item["id"],stars,int(time.time())))
   push(c,uid,"Покупка подтверждена",f"Оплачено «{item['title']}» — {stars} ⭐.")
  else:c.execute("ROLLBACK");return err("unknown payload")
  c.execute("INSERT INTO ma_payments(charge_id,user_id,payload,stars,ts) VALUES(?,?,?,?,?)",(charge,uid,payload,stars,int(time.time())));c.execute("COMMIT")
 return web.json_response({"ok":True})
async def settings(req):
 d,uid=await body(req),req["tg"]["id"]
 with db() as c:
  state(c,req["tg"])
  for k in ("notify","haptics"):
   if k in d:c.execute(f"UPDATE ma_users SET {k}=? WHERE user_id=?",(int(bool(d[k])),uid))
  return web.json_response(state(c,req["tg"]))
async def notifications(req):
 with db() as c:
  rows=c.execute("SELECT title,text,ts,read FROM ma_notifications WHERE user_id=? ORDER BY ts DESC,id DESC LIMIT 50",(req["tg"]["id"],)).fetchall()
  return web.json_response({"items":[dict(x) for x in rows]})
async def read_notes(req):
 with db() as c:c.execute("UPDATE ma_notifications SET read=1 WHERE user_id=?",(req["tg"]["id"],))
 return web.json_response({"ok":True})
async def clear_notes(req):
 with db() as c:c.execute("DELETE FROM ma_notifications WHERE user_id=?",(req["tg"]["id"],))
 return web.json_response({"ok":True})
def make_app():
 init_db();app=web.Application(middlewares=[middleware]);app.router.add_route("OPTIONS","/{tail:.*}",health)
 app.add_routes([web.get("/health",health),web.get("/api/me",me),web.post("/api/invoice",create_invoice),web.post("/internal/payment-confirm",payment_confirm),web.post("/api/settings",settings),web.get("/api/notifications",notifications),web.post("/api/notifications/read",read_notes),web.post("/api/notifications/clear",clear_notes)])
 return app
if __name__=="__main__":web.run_app(make_app(),host="0.0.0.0",port=PORT)
