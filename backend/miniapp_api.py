"""WixAssist Mini App API — aiohttp + SQLite.
Required env: BOT_TOKEN. Optional: DB_PATH, MINIAPP_ORIGIN, PORT.
"""
import hashlib, hmac, json, os, sqlite3, time
from contextlib import contextmanager
from urllib.parse import parse_qsl
from aiohttp import web

BOT_TOKEN = os.environ["BOT_TOKEN"]
DB_PATH = os.getenv("DB_PATH", "bot.db")
ORIGIN = os.getenv("MINIAPP_ORIGIN", "")
PORT = int(os.getenv("PORT", "8080"))
DAY = 86400
SHOP = [
 {"id":"themes","icon":"🎨","title":"Набор тем","desc":"Дополнительные цветовые схемы","price":150},
 {"id":"templates","icon":"🧩","title":"Шаблоны","desc":"Готовые заготовки для проектов","price":300},
 {"id":"priority","icon":"⚡","title":"Приоритет","desc":"Быстрая очередь запросов","price":450},
 {"id":"badge","icon":"🏅","title":"Значок профиля","desc":"Особая отметка рядом с именем","price":100},
]
PLANS = [
 {"id":"m1","title":"1 месяц","note":"30 дней","days":30,"price":500},
 {"id":"m3","title":"3 месяца","note":"Выгоднее на 20%","days":90,"price":1200,"best":True},
 {"id":"y1","title":"12 месяцев","note":"365 дней","days":365,"price":4000},
]
PERKS=["Приоритетная обработка запросов","Расширенные лимиты","Ранний доступ к новым функциям"]
SCHEMA="""
CREATE TABLE IF NOT EXISTS ma_users(user_id INTEGER PRIMARY KEY,name TEXT,username TEXT,balance INTEGER NOT NULL DEFAULT 100,premium_until INTEGER NOT NULL DEFAULT 0,notify INTEGER NOT NULL DEFAULT 1,haptics INTEGER NOT NULL DEFAULT 1,last_bonus INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ma_purchases(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,item TEXT NOT NULL,price INTEGER NOT NULL,ts INTEGER NOT NULL,UNIQUE(user_id,item));
CREATE TABLE IF NOT EXISTS ma_notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,title TEXT NOT NULL,text TEXT NOT NULL,ts INTEGER NOT NULL,read INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ma_n_user ON ma_notifications(user_id,ts);
"""
@contextmanager
def db():
 c=sqlite3.connect(DB_PATH,timeout=15,isolation_level=None);c.row_factory=sqlite3.Row
 c.execute("PRAGMA journal_mode=WAL")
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
  calc=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
  if not hmac.compare_digest(calc,got):return None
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
 return {"user":{"id":uid,"name":name,"username":tg.get("username"),"photo":tg.get("photo_url")},"balance":u["balance"],"premium_until":u["premium_until"],"premium_active":u["premium_until"]>now,"bonus_ready":now-u["last_bonus"]>=DAY,"created":u["created"],"owned":owned,"unread":unread,"settings":{"notify":bool(u["notify"]),"haptics":bool(u["haptics"])},"shop":SHOP,"plans":PLANS,"perks":PERKS}
def err(msg,status=400):return web.json_response({"error":msg},status=status)
@web.middleware
async def middleware(req,handler):
 origin=req.headers.get("Origin","")
 cors={"Access-Control-Allow-Origin":ORIGIN or origin or "*","Access-Control-Allow-Headers":"Authorization, Content-Type","Access-Control-Allow-Methods":"GET, POST, OPTIONS","Vary":"Origin"}
 if req.method=="OPTIONS":return web.Response(status=204,headers=cors)
 if req.path!="/health":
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
async def bonus(req):
 uid,now=req["tg"]["id"],int(time.time())
 with db() as c:
  state(c,req["tg"]);c.execute("BEGIN IMMEDIATE");u=c.execute("SELECT balance,premium_until,last_bonus FROM ma_users WHERE user_id=?",(uid,)).fetchone()
  if now-u["last_bonus"]<DAY:c.execute("ROLLBACK");return err("Бонус уже получен. Возвращайтесь завтра.")
  amount=100 if u["premium_until"]>now else 50
  c.execute("UPDATE ma_users SET balance=balance+?,last_bonus=? WHERE user_id=?",(amount,now,uid));push(c,uid,"Ежедневный бонус",f"Начислено {amount} ◈");c.execute("COMMIT")
  return web.json_response({"amount":amount,"state":state(c,req["tg"])})
async def buy(req):
 uid,item_id=req["tg"]["id"],(await body(req)).get("id");item=next((x for x in SHOP if x["id"]==item_id),None)
 if not item:return err("Товар не найден",404)
 with db() as c:
  state(c,req["tg"]);c.execute("BEGIN IMMEDIATE")
  if c.execute("SELECT 1 FROM ma_purchases WHERE user_id=? AND item=?",(uid,item_id)).fetchone():c.execute("ROLLBACK");return err("Товар уже куплен")
  cur=c.execute("UPDATE ma_users SET balance=balance-? WHERE user_id=? AND balance>=?",(item["price"],uid,item["price"]))
  if not cur.rowcount:c.execute("ROLLBACK");return err("Недостаточно средств")
  c.execute("INSERT INTO ma_purchases(user_id,item,price,ts) VALUES(?,?,?,?)",(uid,item_id,item["price"],int(time.time())))
  push(c,uid,"Покупка",f"Вы купили «{item['title']}» за {item['price']} ◈");c.execute("COMMIT")
  return web.json_response({"state":state(c,req["tg"])})
async def premium(req):
 uid,pid,now=req["tg"]["id"],(await body(req)).get("plan"),int(time.time());plan=next((x for x in PLANS if x["id"]==pid),None)
 if not plan:return err("Тариф не найден",404)
 with db() as c:
  state(c,req["tg"]);c.execute("BEGIN IMMEDIATE");u=c.execute("SELECT premium_until FROM ma_users WHERE user_id=?",(uid,)).fetchone()
  cur=c.execute("UPDATE ma_users SET balance=balance-?,premium_until=? WHERE user_id=? AND balance>=?",(plan["price"],max(now,u["premium_until"])+plan["days"]*DAY,uid,plan["price"]))
  if not cur.rowcount:c.execute("ROLLBACK");return err("Недостаточно средств")
  push(c,uid,"Premium активирован",f"Тариф «{plan['title']}» оплачен: {plan['price']} ◈");c.execute("COMMIT")
  return web.json_response({"state":state(c,req["tg"])})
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
 app.add_routes([web.get("/health",health),web.get("/api/me",me),web.post("/api/bonus",bonus),web.post("/api/shop/buy",buy),web.post("/api/premium/buy",premium),web.post("/api/settings",settings),web.get("/api/notifications",notifications),web.post("/api/notifications/read",read_notes),web.post("/api/notifications/clear",clear_notes)])
 return app
if __name__=="__main__":web.run_app(make_app(),host="0.0.0.0",port=PORT)
