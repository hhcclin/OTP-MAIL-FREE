import math
import os
import re
import time
import urllib.parse
import urllib.request
import json
from flask import Blueprint, request, session, redirect, render_template_string, jsonify
import database_hhcc as db

store_bp = Blueprint("store_hhcc", __name__)

VIA_API_KEY = os.environ.get("VIA_API_KEY", "")
SMM_API_KEY = os.environ.get("SMM_API_KEY", "")
PROFIT_RATE = 1.0 + (float(os.environ.get("PROFIT_PERCENT", "25")) / 100.0)
ADMIN_KEY = os.environ.get("ADMIN_KEY", "hhcc2027")

BANK_ID = os.environ.get("BANK_ID", "STB")
BANK_ACC = os.environ.get("BANK_ACC", "071020259999")
BANK_NAME = os.environ.get("BANK_NAME", "T T T T")

# Bộ nhớ đệm (Cache) 3 phút để web tải siêu tốc không phải chờ API đối tác mỗi lần F5
_CACHE = {"via": (0, []), "smm": (0, [])}

def tinh_gia_ban(gia_goc):
    gia = float(gia_goc) * PROFIT_RATE
    return int(math.ceil(gia / 100.0) * 100) if gia >= 100 else int(math.ceil(gia))

def lay_san_pham_via():
    now = time.time()
    if now - _CACHE["via"][0] < 180 and _CACHE["via"][1]:
        return _CACHE["via"][1]
    if not VIA_API_KEY:
        return []
    url = "https://" + f"muabanvia.org/api/products.php?api_key={VIA_API_KEY}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        ket_qua = []
        # Hỗ trợ cấu trúc JSON CMSNT (categories -> products hoặc list products)
        cats = data.get("categories", data if isinstance(data, list) else [])
        for cat in cats:
            ten_dm = cat.get("name", "Tài Nguyên")
            for p in cat.get("products", [cat] if "price" in cat else []):
                ket_qua.append({
                    "id": str(p.get("id")),
                    "category": ten_dm,
                    "name": p.get("name", ""),
                    "price": tinh_gia_ban(p.get("price", 0)),
                    "stock": int(p.get("amount", p.get("stock", 0))),
                    "desc": p.get("description", ""),
                })
        _CACHE["via"] = (now, ket_qua)
        return ket_qua
    except Exception as e:
        print(f"[HHCC-VIA] Lỗi tải kho VIA: {e}")
        return _CACHE["via"][1]

def lay_dich_vu_smm():
    now = time.time()
    if now - _CACHE["smm"][0] < 300 and _CACHE["smm"][1]:
        return _CACHE["smm"][1]
    if not SMM_API_KEY:
        return []
    url = "https://" + "tangmatlive.org/api/v2"
    payload = urllib.parse.urlencode({"key": SMM_API_KEY, "action": "services"}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        ket_qua = []
        if isinstance(items, list):
            for s in items[:120]:  # Lấy 120 dịch vụ đầu tiên (SMM + Proxy)
                # Rate trên SMM thường tính cho 1000 đơn vị -> quy ra giá mỗi 1 đơn vị hoặc giữ nguyên rate/1000
                rate_goc = float(s.get("rate", 0))
                ket_qua.append({
                    "service": str(s.get("service")),
                    "name": s.get("name", ""),
                    "category": s.get("category", "Dịch Vụ Tương Tác"),
                    "rate_1000": tinh_gia_ban(rate_goc),
                    "min": int(s.get("min", 10)),
                    "max": int(s.get("max", 100000)),
                })
        _CACHE["smm"] = (now, ket_qua)
        return ket_qua
    except Exception as e:
        print(f"[HHCC-SMM] Lỗi tải SMM: {e}")
        return _CACHE["smm"][1]

# ==============================================================================
# WEBHOOK TỰ ĐỘNG CỘNG TIỀN KHI KHÁCH CHUYỂN KHOẢN QUA SEPAY
# ==============================================================================
@store_bp.route("/api/sepay-webhook", methods=["POST"])
def sepay_webhook():
    data = request.get_json(silent=True) or {}
    if data.get("transferType") != "in":
        return jsonify({"success": True, "msg": "Bỏ qua giao dịch tiền ra"})

    tx_id = str(data.get("id", ""))
    amount = int(data.get("transferAmount", 0))
    content = str(data.get("content", "")).upper()

    # Tìm cú pháp nạp tiền: HHCC123 (với 123 là user_id)
    match = re.search(r"HHCC(\d+)", content)
    if not match or amount <= 0:
        return jsonify({"success": True, "msg": "Không khớp cú pháp HHCC<ID>"})

    user_id = int(match.group(1))
    conn = db.get_conn()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO sepay_logs (tx_id, user_id, amount) VALUES (%s, %s, %s);", (tx_id, user_id, amount))
        cur.execute("UPDATE users SET balance = balance + %s WHERE id = %s;", (amount, user_id))
        conn.commit()
        return jsonify({"success": True, "msg": f"Đã cộng {amount}đ cho user {user_id}"})
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "error": str(e)})
    finally:
        cur.close()
        conn.close()

# ==============================================================================
# GIAO DIỆN CHÍNH TRANG WEB HHCC.SPACE (TÔNG ĐEN - VÀNG KIM PHONG THỦY)
# ==============================================================================
STORE_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>HHCC.SPACE — Hệ Thống Cung Cấp Tool, Tài Nguyên, Proxy & Buff Tương Tác</title>
<style>
  :root { --bg: #0e0c07; --card: #19150d; --gold: #eab308; --gold-light: #fef08a; --text: #f8fafc; --muted: #a8a29e; --border: #2e2616; }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', sans-serif; }
  body { background: var(--bg); color: var(--text); line-height: 1.5; }
  header { background: var(--card); border-bottom: 1px solid var(--border); padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; position: sticky; top: 0; z-index: 50; }
  .logo { font-size: 20px; font-weight: 800; color: var(--gold); text-decoration: none; letter-spacing: 0.5px; }
  .nav-links { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .btn { padding: 8px 14px; border-radius: 8px; border: none; font-weight: 700; cursor: pointer; text-decoration: none; font-size: 13px; display: inline-block; }
  .btn-gold { background: var(--gold); color: #09090b; }
  .btn-outline { background: transparent; border: 1px solid var(--gold); color: var(--gold-light); }
  .container { max-width: 1180px; margin: 24px auto; padding: 0 16px; }
  .tabs { display: flex; gap: 8px; margin-bottom: 20px; flex-wrap: wrap; }
  .tab-btn { background: var(--card); color: var(--muted); border: 1px solid var(--border); padding: 10px 18px; border-radius: 10px; font-weight: 700; cursor: pointer; }
  .tab-btn.active { background: var(--gold); color: #09090b; border-color: var(--gold); }
  .section { display: none; }
  .section.active { display: block; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 16px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between; }
  .card h3 { color: var(--gold-light); font-size: 16px; margin-bottom: 6px; }
  .badge { display: inline-block; background: #292112; color: var(--gold); padding: 3px 8px; border-radius: 6px; font-size: 12px; font-weight: 700; margin-bottom: 8px; }
  .price { font-size: 18px; font-weight: 800; color: var(--gold); margin: 10px 0; }
  input, select { width: 100%; padding: 10px; border-radius: 8px; border: 1px solid var(--border); background: #0e0c07; color: white; margin-bottom: 10px; }
  .alert { padding: 12px 16px; border-radius: 8px; margin-bottom: 16px; background: #292112; border-left: 4px solid var(--gold); color: var(--gold-light); }
  table { width: 100%; border-collapse: collapse; background: var(--card); border-radius: 10px; overflow: hidden; }
  th, td { padding: 12px; text-align: left; border-bottom: 1px solid var(--border); font-size: 13px; }
  th { background: #241e12; color: var(--gold); }
  .yt-box { position: relative; padding-bottom: 56.25%; height: 0; overflow: hidden; border-radius: 10px; margin-bottom: 10px; }
  .yt-box iframe { position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0; }
</style>
</head>
<body>
<header>
  <a href="/" class="logo">👑 HHCC.SPACE</a>
  <div class="nav-links">
    <a href="https://okev79.com" target="_blank" class="btn btn-outline">⚡ Web Tạo Mail OTP</a>
    {% if user %}
      <span style="color: var(--gold-light); font-weight: 700;">👤 {{ user.username }} | 💰 {{ "{:,}".format(user.balance) }}đ</span>
      <button class="btn btn-gold" onclick="showTab('nap_tien')">➕ Nạp Tiền</button>
      <a href="/store/logout" class="btn btn-outline">Thoát</a>
    {% else %}
      <button class="btn btn-gold" onclick="showTab('tai_khoan')">🔐 Đăng Nhập / Đăng Ký</button>
    {% endif %}
  </div>
</header>

<div class="container">
  {% if msg %}
    <div class="alert">{{ msg }}</div>
  {% endif %}
  <!-- BANNER GIỚI THIỆU THƯƠNG HIỆU & LOGO HHCC.SPACE -->
  <div style="background: linear-gradient(135deg, #1f1a0f 0%, #120f08 100%); border: 1px solid var(--gold); border-radius: 14px; padding: 22px 24px; margin-bottom: 22px; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 16px;">
    <div style="display: flex; align-items: center; gap: 16px;">
      <!-- Logo SVG Vương Miện Vàng Kim Sắc Nét -->
      <div style="width: 64px; height: 64px; border-radius: 14px; background: var(--gold); color: #09090b; display: flex; align-items: center; justify-content: center; font-size: 30px; font-weight: 900; box-shadow: 0 0 18px rgba(234, 179, 8, 0.35);">
        👑
      </div>
      <div>
        <h1 style="font-size: 22px; color: var(--gold); margin-bottom: 4px; letter-spacing: 0.5px;">HHCC.SPACE — HỆ THỐNG TÀI NGUYÊN & GIẢI PHÁP MMO TỰ ĐỘNG</h1>
        <p style="color: var(--text); font-size: 14px; max-width: 720px;">
          Cung cấp <b>Tool Auto TikTok / Telegram bản quyền</b>, <b>Kho tài nguyên Via / Clone / Gmail / Kênh cổ</b> đồng bộ trực tiếp 24/7, <b>Dịch vụ Buff tương tác & Proxy tốc độ cao</b>. Nạp tiền tự động qua VietQR — Giao hàng tức thì trong 3 giây!
        </p>
      </div>
    </div>
    <div style="display: flex; gap: 8px; flex-wrap: wrap;">
      <a href="https://t.me" target="_blank" class="btn btn-gold">✈️ Hỗ Trợ Telegram</a>
      <a href="https://youtube.com" target="_blank" class="btn btn-outline">🎬 Kênh YouTube</a>
    </div>
  </div>

  <div class="tabs">
    <button class="tab-btn active" onclick="showTab('tool_local')">🤖 Tool & App Siêu Nhẹ</button>
    <button class="tab-btn" onclick="showTab('kho_via')">📦 Kho Tài Nguyên (Via/Clone)</button>
    <button class="tab-btn" onclick="showTab('buff_proxy')">🚀 Buff Tương Tác & Proxy</button>
    <button class="tab-btn" onclick="showTab('youtube_hub')">🎬 Video Hướng Dẫn YouTube</button>
    {% if user %}
      <button class="tab-btn" onclick="showTab('lich_su')">📜 Lịch Sử Đơn Hàng</button>
    {% endif %}
  </div>

  <!-- TAB 1: TOOL BẢN QUYỀN & ỨNG DỤNG SIÊU NHẸ -->
  <div id="tool_local" class="section active">
    <div class="grid">
      {% for t in local_tools %}
      <div class="card">
        <div>
          <span class="badge">Bản Quyền Chính Chủ</span>
          <h3>{{ t.name }}</h3>
          <p style="color: var(--muted); font-size: 13px;">{{ t.description }}</p>
        </div>
        <div>
          <div class="price">{{ "{:,}".format(t.price) }} VNĐ</div>
          <form method="POST" action="/store/buy-local">
            <input type="hidden" name="tool_id" value="{{ t.id }}">
            <button type="submit" class="btn btn-gold" style="width:100%;">🛒 Mua Ngay & Nhận Key</button>
          </form>
        </div>
      </div>
      {% else %}
      <div class="card">
        <h3>🎵 Bộ Tool Auto TikTok / Tele & Studio Video</h3>
        <p style="color: var(--muted); font-size: 13px; margin-top: 8px;">Admin đang cập nhật thêm gói Key mới. Liên hệ trực tiếp Telegram @linhhcc hoặc Zalo 0787789195 để nhận bản dùng thử!</p>
      </div>
      {% endfor %}
    </div>
  </div>

  <!-- TAB 2: KHO TÀI NGUYÊN (MUABANVIA.ORG) -->
  <div id="kho_via" class="section">
    <div class="grid">
      {% for p in via_products %}
      <div class="card">
        <div>
          <span class="badge">{{ p.category }} • Còn: {{ p.stock }}</span>
          <h3>{{ p.name }}</h3>
          <p style="color: var(--muted); font-size: 12px;">{{ p.desc }}</p>
        </div>
        <div>
          <div class="price">{{ "{:,}".format(p.price) }}đ / nick</div>
          <form method="POST" action="/store/buy-via" style="display:flex; gap:6px;">
            <input type="hidden" name="via_id" value="{{ p.id }}">
            <input type="hidden" name="via_name" value="{{ p.name }}">
            <input type="hidden" name="via_price" value="{{ p.price }}">
            <input type="number" name="amount" value="1" min="1" max="{{ p.stock if p.stock > 0 else 1 }}" style="width:70px; margin:0;">
            <button type="submit" class="btn btn-gold" style="flex:1;">Mua Ngay</button>
          </form>
        </div>
      </div>
      {% else %}
      <div class="card"><p>Đang đồng bộ danh sách tài nguyên từ kho đối tác...</p></div>
      {% endfor %}
    </div>
  </div>

  <!-- TAB 3: BUFF TƯƠNG TÁC & PROXY (TANGMATLIVE.ORG) -->
  <div id="buff_proxy" class="section">
    <div class="card" style="max-width: 650px; margin: 0 auto;">
      <h3>🚀 Đặt Đơn Buff Tương Tác & Mua Proxy Tự Động</h3>
      <form method="POST" action="/store/order-smm" style="margin-top: 12px;">
        <label style="font-size:13px; color:var(--muted);">Chọn Dịch Vụ / Gói Proxy:</label>
        <select name="service_id" required>
          {% for s in smm_services %}
            <option value="{{ s.service }}|{{ s.rate_1000 }}|{{ s.name }}">[{{ s.category }}] {{ s.name }} — {{ "{:,}".format(s.rate_1000) }}đ / 1000</option>
          {% endfor %}
        </select>
        <label style="font-size:13px; color:var(--muted);">Link Video / Kênh / Hoặc Ghi Chú Proxy:</label>
        <input type="text" name="link" placeholder="https://tiktok.com@..." required>
        <label style="font-size:13px; color:var(--muted);">Số Lượng:</label>
        <input type="number" name="quantity" value="100" min="1" required>
        <button type="submit" class="btn btn-gold" style="width:100%;">⚡ Tạo Đơn Ngay</button>
      </form>
    </div>
  </div>

  <!-- TAB 4: VIDEO YOUTUBE HƯỚNG DẪN (@HHCCLIN) -->
  <div id="youtube_hub" class="section">
    <div class="grid">
      {% for v in videos %}
      <div class="card">
        <div class="yt-box">
          <iframe src="https://youtube.com{{ v.youtube_id }}" allowfullscreen></iframe>
        </div>
        <h3>{{ v.title }}</h3>
      </div>
      {% else %}
      <div class="card">
        <h3>🎬 Kênh YouTube Hướng Dẫn Chính Thức: @hhcclin</h3>
        <p style="color:var(--muted); font-size:13px; margin-top:6px;">Xem toàn bộ video hướng dẫn sử dụng Tool và nhận tài nguyên miễn phí tại kênh YouTube @hhcclin.</p>
      </div>
      {% endfor %}
    </div>
  </div>

  <!-- TAB 5: NẠP TIỀN TỰ ĐỘNG VIETQR + SEPAY -->
  {% if user %}
  <div id="nap_tien" class="section">
    <div class="card" style="max-width: 520px; margin: 0 auto; text-align:center;">
      <h3>💳 NẠP TIỀN TỰ ĐỘNG 24/7 (Cộng sau 5 giây)</h3>
      <img src="https://img.vietqr.io/image/{{ bank_id }}-{{ bank_acc }}-compact2.png?addInfo=HHCC{{ user.id }}&accountName={{ bank_name }}" style="width:240px; border-radius:10px; margin:14px auto; display:block;" alt="QR Nap Tien">
      <p style="color:var(--muted); font-size:13px; margin-bottom:8px;">Quét mã QR bên trên hoặc chuyển khoản đúng nội dung để hệ thống tự động cộng số dư:</p>
      <p>Ngân hàng: <b>{{ bank_id }}</b> — STK: <b style="color:var(--gold);">{{ bank_acc }}</b></p>
      <p style="margin-top:6px;">Nội dung chuyển khoản bắt buộc: <span class="badge" style="font-size:16px;">HHCC{{ user.id }}</span></p>
    </div>
  </div>
  {% endif %}

  <!-- TAB 6: ĐĂNG NHẬP / ĐĂNG KÝ -->
  <div id="tai_khoan" class="section">
    <div class="grid" style="max-width: 720px; margin: 0 auto;">
      <div class="card">
        <h3>🔐 Đăng Nhập</h3>
        <form method="POST" action="/store/login" style="margin-top:10px;">
          <input type="text" name="username" placeholder="Tên đăng nhập" required>
          <input type="password" name="password" placeholder="Mật khẩu" required>
          <button type="submit" class="btn btn-gold" style="width:100%;">Đăng Nhập</button>
        </form>
      </div>
      <div class="card">
        <h3>📝 Đăng Ký Tài Khoản Mới</h3>
        <form method="POST" action="/store/register" style="margin-top:10px;">
          <input type="text" name="username" placeholder="Tên đăng nhập (viết liền không dấu)" required>
          <input type="password" name="password" placeholder="Mật khẩu" required>
          <button type="submit" class="btn btn-outline" style="width:100%;">Tạo Tài Khoản</button>
        </form>
      </div>
    </div>
  </div>

  <!-- TAB 7: LỊCH SỬ ĐƠN HÀNG -->
  {% if user %}
  <div id="lich_su" class="section">
    <table>
      <thead>
        <tr>
          <th>Mã Đơn</th>
          <th>Loại</th>
          <th>Sản Phẩm / Dịch Vụ</th>
          <th>Tổng Tiền</th>
          <th>Dữ Liệu / Trạng Thái</th>
        </tr>
      </thead>
      <tbody>
        {% for o in orders %}
        <tr>
          <td>#{{ o.id }}</td>
          <td>{{ o.category }}</td>
          <td>{{ o.item_name }} (x{{ o.quantity }})</td>
          <td>{{ "{:,}".format(o.total_price) }}đ</td>
          <td><code style="color:#4ade80;">{{ o.result_data }}</code></td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% endif %}
</div>

<script>
function showTab(id) {
  document.querySelectorAll('.section').forEach(el => el.classList.remove('active'));
  document.getElementById(id).classList.add('active');
}
</script>
</body>
</html>
"""

def render_trang_chu_hhcc(msg=""):
    user = db.lay_user_theo_id(session["user_id"]) if session.get("user_id") else None
    conn = db.get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM local_products ORDER BY id DESC;")
    local_tools = cur.fetchall()
    cur.execute("SELECT * FROM youtube_videos ORDER BY id DESC;")
    videos = cur.fetchall()
    orders = []
    if user:
        cur.execute("SELECT * FROM orders WHERE user_id = %s ORDER BY id DESC LIMIT 30;", (user["id"],))
        orders = cur.fetchall()
    cur.close()
    conn.close()

    return render_template_string(
        STORE_HTML,
        user=user,
        msg=msg,
        local_tools=local_tools,
        videos=videos,
        orders=orders,
        via_products=lay_san_pham_via(),
        smm_services=lay_dich_vu_smm(),
        bank_id=BANK_ID,
        bank_acc=BANK_ACC,
        bank_name=BANK_NAME,
    )

@store_bp.route("/store/register", methods=["POST"])
def route_register():
    ok, msg = db.dang_ky_user(request.form.get("username", ""), request.form.get("password", ""))
    return render_trang_chu_hhcc(msg)

@store_bp.route("/store/login", methods=["POST"])
def route_login():
    u = db.dang_nhap_user(request.form.get("username", ""), request.form.get("password", ""))
    if not u:
        return render_trang_chu_hhcc("❌ Sai tên đăng nhập hoặc mật khẩu!")
    session["user_id"] = u["id"]
    return redirect("/")

@store_bp.route("/store/logout")
def route_logout():
    session.pop("user_id", None)
    return redirect("/")

@store_bp.route("/store/buy-local", methods=["POST"])
def route_buy_local():
    if not session.get("user_id"):
        return render_trang_chu_hhcc("⚠️ Vui lòng đăng nhập trước khi mua Tool!")
    tool_id = int(request.form.get("tool_id", 0))
    conn = db.get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM local_products WHERE id = %s;", (tool_id,))
    tool = cur.fetchone()
    if not tool:
        cur.close()
        conn.close()
        return render_trang_chu_hhcc("❌ Sản phẩm không tồn tại!")

    keys = [k.strip() for k in (tool["stock_keys"] or "").splitlines() if k.strip()]
    if not keys:
        cur.close()
        conn.close()
        return render_trang_chu_hhcc("⚠️ Kho Key của sản phẩm này tạm hết! Vui lòng nhắn @linhhcc để nạp thêm.")

    moi = db.cap_nhat_so_du(session["user_id"], -tool["price"])
    if moi is None:
        cur.close()
        conn.close()
        return render_trang_chu_hhcc("❌ Số dư ví không đủ! Vui lòng nạp thêm tiền.")

    key_giao = keys.pop(0)
    cur.execute("UPDATE local_products SET stock_keys = %s WHERE id = %s;", ("\n".join(keys), tool_id))
    res_text = f"Key: {key_giao} | Link tải: {tool['download_url']}"
    cur.execute(
        "INSERT INTO orders (user_id, category, item_name, quantity, total_price, result_data) VALUES (%s, %s, %s, %s, %s, %s);",
        (session["user_id"], "Tool Bản Quyền", tool["name"], 1, tool["price"], res_text)
    )
    conn.commit()
    cur.close()
    conn.close()
    return render_trang_chu_hhcc("🎉 Mua Tool thành công! Xem Key và link tải trong tab 'Lịch Sử Đơn Hàng'.")

@store_bp.route("/store/buy-via", methods=["POST"])
def route_buy_via():
    if not session.get("user_id"):
        return render_trang_chu_hhcc("⚠️ Vui lòng đăng nhập trước khi mua hàng!")
    via_id = request.form.get("via_id")
    via_name = request.form.get("via_name")
    unit_price = int(request.form.get("via_price", 0))
    amount = max(1, int(request.form.get("amount", 1)))
    total = unit_price * amount

    moi = db.cap_nhat_so_du(session["user_id"], -total)
    if moi is None:
        return render_trang_chu_hhcc("❌ Số dư ví không đủ! Vui lòng bấm 'Nạp Tiền' để nạp thêm.")

    url = "https://" + "muabanvia.org/api/buy_product"
    payload = urllib.parse.urlencode({"api_key": VIA_API_KEY, "id": via_id, "amount": amount}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        if res.get("status") == "success" or "data" in res:
            du_lieu_tra = json.dumps(res.get("data", res), ensure_ascii=False)
            conn = db.get_conn()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO orders (user_id, category, item_name, quantity, total_price, result_data) VALUES (%s, %s, %s, %s, %s, %s);",
                (session["user_id"], "Tài Nguyên", via_name, amount, total, du_lieu_tra)
            )
            conn.commit()
            cur.close()
            conn.close()
            _CACHE["via"] = (0, [])
            return render_trang_chu_hhcc("🎉 Mua thành công! Xem tài nguyên đã xuất trong tab 'Lịch Sử Đơn Hàng'.")
        else:
            db.cap_nhat_so_du(session["user_id"], total)
            return render_trang_chu_hhcc(f"❌ Kho đối tác báo lỗi: {res.get('msg', 'Hết hàng')}")
    except Exception as e:
        db.cap_nhat_so_du(session["user_id"], total)
        return render_trang_chu_hhcc(f"❌ Lỗi kết nối kho đối tác: {e}")

@store_bp.route("/store/order-smm", methods=["POST"])
def route_order_smm():
    if not session.get("user_id"):
        return render_trang_chu_hhcc("⚠️ Vui lòng đăng nhập trước khi đặt đơn!")
    raw = request.form.get("service_id", "").split("|")
    if len(raw) < 3:
        return render_trang_chu_hhcc("❌ Dịch vụ không hợp lệ!")
    srv_id, rate_1000, srv_name = raw[0], int(raw[1]), raw[2]
    link = request.form.get("link", "").strip()
    qty = max(1, int(request.form.get("quantity", 1)))
    total = max(100, int(math.ceil((rate_1000 / 1000.0) * qty)))

    moi = db.cap_nhat_so_du(session["user_id"], -total)
    if moi is None:
        return render_trang_chu_hhcc("❌ Số dư ví không đủ! Vui lòng bấm 'Nạp Tiền' để nạp thêm.")

    url = "https://" + "tangmatlive.org/api/v2"
    payload = urllib.parse.urlencode({
        "key": SMM_API_KEY, "action": "add", "service": srv_id, "link": link, "quantity": qty
    }).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        if "order" in res:
            conn = db.get_conn()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO orders (user_id, category, item_name, quantity, total_price, result_data) VALUES (%s, %s, %s, %s, %s, %s);",
                (session["user_id"], "Buff / Proxy", srv_name, qty, total, f"Mã đơn đối tác: #{res['order']}")
            )
            conn.commit()
            cur.close()
            conn.close()
            return render_trang_chu_hhcc(f"🚀 Đã đẩy đơn thành công! Mã theo dõi: #{res['order']}")
        else:
            db.cap_nhat_so_du(session["user_id"], total)
            return render_trang_chu_hhcc(f"❌ Lỗi tạo đơn: {res.get('error', 'Không xác định')}")
    except Exception as e:
        db.cap_nhat_so_du(session["user_id"], total)
        return render_trang_chu_hhcc(f"❌ Lỗi kết nối SMM: {e}")

@store_bp.route("/store/admin", methods=["GET", "POST"])
def route_store_admin():
    if request.args.get("key") != ADMIN_KEY:
        return "⛔ Sai mật khẩu quản trị!", 403
    conn = db.get_conn()
    cur = conn.cursor()
    msg = ""
    if request.method == "POST":
        act = request.form.get("act")
        if act == "add_tool":
            cur.execute(
                "INSERT INTO local_products (name, description, price, stock_keys, download_url) VALUES (%s, %s, %s, %s, %s);",
                (
                    request.form.get("name"),
                    request.form.get("desc"),
                    int(request.form.get("price", 0)),
                    request.form.get("keys", ""),
                    request.form.get("download_url", ""),
                )
            )
            conn.commit()
            msg = "✅ Đã thêm Tool & nạp Key thành công!"
        elif act == "add_video":
            raw_yt = request.form.get("yt_url", "").strip()
            yt_id = raw_yt.split("v=")[-1].split("&")[0].split("/")[-1]
            cur.execute("INSERT INTO youtube_videos (title, youtube_id) VALUES (%s, %s);", (request.form.get("title"), yt_id))
            conn.commit()
            msg = "✅ Đã đăng Video YouTube lên trang chủ!"
        elif act == "add_balance":
            uname = request.form.get("username", "").strip().lower()
            amt = int(request.form.get("amount", 0))
            cur.execute("UPDATE users SET balance = balance + %s WHERE username = %s;", (amt, uname))
            conn.commit()
            msg = f"✅ Đã cộng {amt:,}đ cho tài khoản {uname}!"

    cur.close()
    conn.close()
    return f"""
    <html><head><meta charset="UTF-8"><title>Admin HHCC.SPACE</title></head>
    <body style="background:#0e0c07;color:#fef08a;font-family:sans-serif;padding:24px;max-width:650px;margin:auto;">
      <h2>👑 QUẢN TRỊ CỬA HÀNG HHCC.SPACE</h2>
      <p style="color:#4ade80;">{msg}</p>
      <hr style="border-color:#2e2616;margin:16px 0;">
      <h3>1. Thêm Tool Bản Quyền / App Siêu Nhẹ</h3>
      <form method="POST">
        <input type="hidden" name="act" value="add_tool">
        <input name="name" placeholder="Tên Tool (VD: Tool Auto TikTok Pro 1 Tháng)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="desc" placeholder="Mô tả ngắn gọn tính năng" style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="price" type="number" placeholder="Giá bán (VNĐ)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="download_url" placeholder="Link tải phần mềm (Google Drive)" style="width:100%;padding:8px;margin:4px 0;"><br>
        <textarea name="keys" rows="4" placeholder="Danh sách Key (Mỗi dòng 1 Key)" style="width:100%;padding:8px;margin:4px 0;"></textarea><br>
        <button type="submit" style="background:#eab308;color:#000;font-weight:bold;padding:10px 16px;border:none;border-radius:6px;cursor:pointer;">💾 Lưu Sản Phẩm</button>
      </form>
      <hr style="border-color:#2e2616;margin:16px 0;">
      <h3>2. Đăng Video YouTube Hướng Dẫn Lên Web</h3>
      <form method="POST">
        <input type="hidden" name="act" value="add_video">
        <input name="title" placeholder="Tiêu đề video" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="yt_url" placeholder="Dán link YouTube (VD: https://youtube.com...)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <button type="submit" style="background:#eab308;color:#000;font-weight:bold;padding:10px 16px;border:none;border-radius:6px;cursor:pointer;">🎬 Đăng Video</button>
      </form>
      <hr style="border-color:#2e2616;margin:16px 0;">
      <h3>3. Cộng / Trừ Tiền Thủ Công Cho Khách</h3>
      <form method="POST">
        <input type="hidden" name="act" value="add_balance">
        <input name="username" placeholder="Tên đăng nhập khách" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="amount" type="number" placeholder="Số tiền cộng (nhập số âm để trừ)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <button type="submit" style="background:#eab308;color:#000;font-weight:bold;padding:10px 16px;border:none;border-radius:6px;cursor:pointer;">💰 Cập Nhật Số Dư</button>
      </form>
    </body></html>
    """
