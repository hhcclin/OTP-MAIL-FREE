import math
import os
import re
import time
import urllib.parse
import urllib.request
import urllib.error
import json
from flask import Blueprint, request, session, redirect, render_template_string, jsonify
import database_hhcc as db

store_bp = Blueprint("store_hhcc", __name__)
@store_bp.route("/hhcc-logo.svg")
def favicon_hhcc():
    svg = (
        '<svg xmlns="http://w3.org" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="14" fill="#09111e"/>'
        '<path d="M12 46h40l4-24-14 10-10-18-10 18-14-10 4 24zm2 4h36v4H14v-4z" fill="#eab308"/>'
        '</svg>'
    )
    return svg, 200, {"Content-Type": "image/svg+xml", "Cache-Control": "no-cache"}

VIA_API_KEY = os.environ.get("VIA_API_KEY", "")
SMM_API_KEY = os.environ.get("SMM_API_KEY", "")
PROFIT_RATE = 1.0 + (float(os.environ.get("PROFIT_PERCENT", "25")) / 100.0)
ADMIN_KEY = os.environ.get("ADMIN_KEY", "hhcc2027")

BANK_ID = os.environ.get("BANK_ID", "STB")
BANK_ACC = os.environ.get("BANK_ACC", "071020259999")
BANK_NAME = os.environ.get("BANK_NAME", "T T T T")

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
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        ket_qua = []
        cats = data.get("categories", data if isinstance(data, list) else [])
        for cat in cats:
            ten_dm = cat.get("name", "Tài Nguyên")
            for p in cat.get("products", [cat] if "price" in cat else []):
                stock = int(p.get("amount", p.get("stock", 0)))
                if stock <= 0:
                    continue
                ket_qua.append({
                    "id": str(p.get("id")),
                    "category": ten_dm,
                    "name": p.get("name", ""),
                    "price": tinh_gia_ban(p.get("price", 0)),
                    "stock": stock,
                    "desc": re.sub(r"<[^>]*?>", "", str(p.get("description", ""))),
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
        if isinstance(items, dict):
            items = items.get("data", items.get("services", []))
        ket_qua = []
        if isinstance(items, list):
            for s in items:
                rate_goc = float(s.get("rate", 0)) * 1000
                ket_qua.append({
                    "service": str(s.get("service")),
                    "name": s.get("name", ""),
                    "category": s.get("category", "Buff Tương Tác"),
                    "rate_1000": tinh_gia_ban(rate_goc),
                    "min": int(s.get("min", 10)),
                    "max": int(s.get("max", 100000)),
                })
        _CACHE["smm"] = (now, ket_qua)
        return ket_qua
    except Exception as e:
        print(f"[HHCC-SMM] Lỗi tải SMM: {e}")
        return _CACHE["smm"][1]

@store_bp.route("/api/sepay-webhook", methods=["POST"])
def sepay_webhook():
    data = request.get_json(silent=True) or {}
    if data.get("transferType") != "in":
        return jsonify({"success": True, "msg": "Bỏ qua giao dịch tiền ra"})
    tx_id = str(data.get("id", ""))
    amount = int(data.get("transferAmount", 0))
    content = str(data.get("content", "")).upper()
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
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "error": str(e)})
    finally:
        cur.close()
        conn.close()

STORE_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>HHCC.SPACE — Tool Auto TikTok, Telegram & Kho Tài Nguyên MMO</title>
<!-- LOGO VƯƠNG MIỆN VÀNG KIM HIỂN THỊ TRÊN TAB TRÌNH DUYỆT (FAVICON) -->
<link rel="icon" type="image/svg+xml" href="/hhcc-logo.svg?v=3">
<link rel="shortcut icon" href="/favicon.ico?v=2">
<link rel="preconnect" href="https://gstatic.com" crossorigin>
<link href="https://googleapis.com" rel="stylesheet">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Inter", sans-serif; -webkit-font-smoothing: antialiased; letter-spacing: -0.01em; }
  body { background-color: #09111e; color: #f8fafc; min-height: 100vh; display: flex; flex-direction: column; }

  /* THANH HEADER ĐỈNH TRANG */
  header { background: #0d1829; border-bottom: 1px solid #1e3252; padding: 12px 24px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; position: sticky; top: 0; z-index: 100; }
  .brand { display: flex; align-items: center; gap: 10px; text-decoration: none; }
  .brand-icon { width: 34px; height: 34px; background: #eab308; color: #09111e; border-radius: 9px; display: flex; align-items: center; justify-content: center; }
  .brand-text { font-size: 19px; font-weight: 800; color: #ffffff; letter-spacing: 0.4px; }
  .brand-text span { color: #facc15; }

  .btn { padding: 8px 15px; border-radius: 8px; border: none; font-weight: 700; cursor: pointer; text-decoration: none; font-size: 13px; display: inline-flex; align-items: center; gap: 6px; transition: 0.2s; }
  .btn-gold { background: #eab308; color: #09111e; font-weight: 800; }
  .btn-gold:hover { background: #facc15; transform: translateY(-1px); }
  .btn-outline { background: #132238; border: 1px solid #264069; color: #f8fafc; }
  .btn-outline:hover { border-color: #eab308; }

  /* BỐ CỤC CHÍNH: SIDEBAR TRÁI + NỘI DUNG PHẢI */
  .layout { display: flex; flex: 1; }
  .sidebar { width: 300px; background: #0d1829; border-right: 1px solid #1e3252; padding: 18px 14px; flex-shrink: 0; }
  .group-title { font-size: 17px; font-weight: 800; color: #ffffff; letter-spacing: 0.4px; text-transform: uppercase; margin: 22px 0 10px 10px; }
  .group-title:first-child { margin-top: 4px; }

  .menu-item { display: flex; align-items: center; justify-content: space-between; padding: 11px 13px; border-radius: 10px; color: #cbd5e1; cursor: pointer; transition: 0.2s; margin-bottom: 4px; font-size: 14px; font-weight: 500; }
  .menu-item:hover { background: #152540; color: #ffffff; }
  .menu-item.active { background: #1a2e4f; color: #ffffff; border: 1px solid #2d4b7a; }
  .menu-left { display: flex; align-items: center; gap: 11px; }
  .menu-left svg { width: 19px; height: 19px; color: #94a3b8; flex-shrink: 0; }
  .menu-item.active .menu-left svg, .menu-item:hover .menu-left svg { color: #facc15; }
  .arrow { font-size: 12px; color: #64748b; transition: transform 0.2s; }
  .menu-item.open .arrow { transform: rotate(90deg); }

  .submenu { display: none; padding-left: 14px; margin-bottom: 8px; }
  .submenu.show { display: block; }
  .sub-item { padding: 8px 12px; font-size: 13px; color: #94a3b8; border-radius: 8px; cursor: pointer; display: flex; justify-content: space-between; align-items: center; }
  .sub-item:hover { color: #ffffff; background: rgba(255,255,255,0.06); }
  .badge { background: #172742; color: #cbd5e1; font-size: 11px; padding: 2px 7px; border-radius: 6px; font-weight: 600; }

  .main { flex: 1; padding: 24px 28px; overflow-y: auto; }
  .alert { padding: 12px 16px; border-radius: 10px; margin-bottom: 18px; background: #172742; border-left: 4px solid #eab308; color: #ffffff; font-size: 14px; }

  /* KHU VỰC NHẤN MẠNH TOOL TIKTOK & TOOL TELEGRAM NỔI BẬT NHẤT TRANG */
  .spotlight-wrap { margin-bottom: 28px; }
  .spotlight-title { font-size: 18px; font-weight: 800; color: #ffffff; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }
  .spotlight-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 18px; }
  .spot-card { background: linear-gradient(145deg, #13233d 0%, #0d1829 100%); border: 1.5px solid #eab308; border-radius: 16px; padding: 22px; position: relative; box-shadow: 0 8px 28px rgba(0,0,0,0.35); display: flex; flex-direction: column; justify-content: space-between; }
  .spot-tag { position: absolute; top: 16px; right: 16px; background: #eab308; color: #09111e; font-size: 11px; font-weight: 800; padding: 3px 10px; border-radius: 20px; text-transform: uppercase; }
  .spot-head { display: flex; align-items: center; gap: 14px; margin-bottom: 14px; }
  .spot-logo { width: 48px; height: 48px; border-radius: 12px; background: #1b3154; display: flex; align-items: center; justify-content: center; color: #ffffff; flex-shrink: 0; border: 1px solid #2f4f82; }
  .spot-card h3 { font-size: 18px; font-weight: 800; color: #ffffff; }
  .spot-list { list-style: none; margin-bottom: 18px; font-size: 13.5px; color: #e2e8f0; }
  .spot-list li { margin-bottom: 6px; padding-left: 16px; position: relative; }
  .spot-list li::before { content: "✓"; position: absolute; left: 0; color: #facc15; font-weight: 800; }
  .spot-footer { display: flex; justify-content: space-between; align-items: center; border-top: 1px solid #1e3252; padding-top: 14px; }

  .section-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; border-bottom: 1px solid #1e3252; padding-bottom: 12px; flex-wrap: wrap; gap: 10px; }
  .section-bar h2 { font-size: 18px; color: #ffffff; font-weight: 700; }
  .search-box { background: #0d1829; border: 1px solid #264069; color: #ffffff; padding: 8px 14px; border-radius: 8px; width: 260px; font-size: 13px; }
  .product-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px; }
  .card { background: #0f1c30; border: 1px solid #1e3252; border-radius: 12px; padding: 16px; display: flex; flex-direction: column; justify-content: space-between; transition: 0.2s; }
  .card:hover { border-color: #385c94; }
  .card h4 { font-size: 14.5px; color: #ffffff; font-weight: 600; margin-bottom: 8px; line-height: 1.4; }
  .card p { font-size: 13px; color: #cbd5e1; margin-bottom: 14px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.5; }
  .card-footer { display: flex; justify-content: space-between; align-items: center; border-top: 1px solid #1e3252; padding-top: 12px; }

  .price { color: #facc15; font-weight: 800; font-size: 16px; }
  .stock { font-size: 12px; color: #94a3b8; }
  input[type="text"], input[type="password"], input[type="number"], select { width: 100%; padding: 10px 12px; border-radius: 8px; border: 1px solid #264069; background: #09111e; color: #ffffff; margin-bottom: 10px; font-size: 13.5px; }
  .panel-box { display: none; }
  .panel-box.active { display: block; }
  table { width: 100%; border-collapse: collapse; background: #0f1c30; border-radius: 10px; overflow: hidden; }
  th, td { padding: 12px; text-align: left; border-bottom: 1px solid #1e3252; font-size: 13px; color: #ffffff; }
  th { background: #152540; color: #94a3b8; }
  .yt-box { position: relative; padding-bottom: 56.25%; height: 0; overflow: hidden; border-radius: 10px; margin-bottom: 10px; }
  .yt-box iframe { position: absolute; top: 0; left: 0; width: 100%; height: 100%; border: 0; }
  @media (max-width: 820px) { .layout { flex-direction: column; } .sidebar { width: 100%; border-right: none; border-bottom: 1px solid #1e3252; } }
</style>
</head>
<body>
<header>
  <a href="/" class="brand">
    <div class="brand-icon">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M5 16L3 5l5.5 5L12 4l3.5 6L21 5l-2 11H5zm14 3c0 .6-.4 1-1 1H6c-.6 0-1-.4-1-1v-1h14v1z"/></svg>
    </div>
    <div class="brand-text">HHCC<span>.SPACE</span></div>
  </a>
  <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
    <a href="https://okev79.com" target="_blank" class="btn btn-outline">Web Tạo Mail OTP</a>
    <button class="btn btn-outline" onclick="openPanel('youtube_box')">KÊNH VIDEO HDSD</button>
    {% if user %}
      <span style="color:#ffffff; font-weight:700; font-size:13px; padding:0 6px;">{{ user.username }} • <b style="color:#facc15;">{{ "{:,}".format(user.balance) }}đ</b></span>
      <button class="btn btn-gold" onclick="openPanel('nap_box')">Nạp Tiền</button>
      <button class="btn btn-outline" onclick="openPanel('history_box')">Lịch Sử</button>
      <a href="/store/logout" class="btn btn-outline">Thoát</a>
    {% else %}
      <button class="btn btn-gold" onclick="openPanel('auth_box')">Đăng Nhập / Đăng Ký</button>
    {% endif %}
  </div>
</header>

<div class="layout">
  <aside class="sidebar" id="sidebar"></aside>

  <main class="main">
    {% if msg %}
      <div class="alert">{{ msg }}</div>
    {% endif %}

    <!-- KHU VỰC SPOTLIGHT: NHẤN MẠNH TOOL TIKTOK & TOOL TELEGRAM NỔI BẬT NHẤT -->
    <div class="spotlight-wrap">
      <div class="spotlight-title">
        <span style="color:#facc15;">★</span> PHẦN MỀM ĐỘC QUYỀN HHCC.SPACE (TỰ ĐỘNG HÓA ĐA LUỒNG)
      </div>
      <div class="spotlight-grid">
        <!-- THẺ 1: TOOL AUTO TIKTOK PRO -->
        <div class="spot-card">
          <span class="spot-tag">Bán Chạy Nhất</span>
          <div>
            <div class="spot-head">
              <div class="spot-logo">
                <svg width="26" height="26" viewBox="0 0 24 24" fill="currentColor"><path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-5.2 1.74 2.89 2.89 0 0 1 2.31-4.64 2.93 2.93 0 0 1 .88.13V9.4a6.84 6.84 0 0 0-1-.05A6.33 6.33 0 0 0 5 20.1a6.34 6.34 0 0 0 10.86-4.43v-7a8.16 8.16 0 0 0 4.77 1.52v-3.4a4.85 4.85 0 0 1-1-.1z"/></svg>
              </div>
              <div>
                <h3>Tool Auto TikTok Pro (Đa Profile)</h3>
                <span style="font-size:12px; color:#94a3b8;">Nuôi dàn nick • Treo chờ lệnh • Lướt & Seeding</span>
              </div>
            </div>
            <ul class="spot-list">
              <li>Chạy song song hàng chục Profile độc lập, chống dính Captcha</li>
              <li>Tự động lướt video, thả tim, follow, comment theo kịch bản</li>
              <li>Tích hợp Studio cắt ghép video & che vùng API tự động</li>
            </ul>
          </div>
          <div class="spot-footer">
            <div>
              <div class="price">Từ 399.000đ / tháng</div>
              <div class="stock">Kích hoạt Key tự động 24/7</div>
            </div>
            <div style="display:flex; gap:8px;">
              <a href="https://github.com/hhcclin/tiktok-update/releases/download/v3.8/TikTokMarketingPro_v3.8.zip" target="_blank" class="btn btn-outline">Dùng Thử</a>
              <a href="https://t.me/linhhcc" target="_blank" class="btn btn-gold">Mua Key</a>
            </div>
          </div>
        </div>

        <!-- THẺ 2: TOOL AUTO TELEGRAM PRO -->
        <div class="spot-card">
          <span class="spot-tag">Siêu Nhẹ</span>
          <div>
            <div class="spot-head">
              <div class="spot-logo">
                <svg width="26" height="26" viewBox="0 0 24 24" fill="currentColor"><path d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg>
              </div>
              <div>
                <h3>Tool Auto Telegram & Quản Lý Session</h3>
                <span style="font-size:12px; color:#94a3b8;">Kéo mem • Spam tin nhắn • Nuôi Tdata/Session</span>
              </div>
            </div>
            <ul class="spot-list">
              <li>Quản lý hàng trăm tài khoản Telegram Tdata / Session siêu mượt</li>
              <li>Tự động kéo thành viên, gửi tin nhắn nhóm & seeding kênh</li>
              <li>Hỗ trợ gắn Proxy riêng biệt cho từng phiên đăng nhập</li>
            </ul>
          </div>
          <div class="spot-footer">
            <div>
              <div class="price">Từ 499.000đ / tháng</div>
              <div class="stock">Hỗ trợ cài đặt qua Ultraview</div>
            </div>
            <div style="display:flex; gap:8px;">
              <a href="https://github.com/hhcclin/telegram-update/releases/download/v2.4/TelegramMarketingPro.exe"_blank" class="btn btn-outline">Dùng Thử</a>
              <a href="https://t.me/linhhcc" target="_blank" class="btn btn-gold">Mua Key</a>
            </div>
          </div>
        </div>
      </div>

      {% if local_tools %}
      <div class="product-grid" id="local-tools-grid" style="margin-top:16px;">
        {% for t in local_tools %}
        <div class="card" style="border-color:#eab308;">
          <div>
            <h4>{{ t.name }}</h4>
            <p>{{ t.description }}</p>
          </div>
          <div class="card-footer">
            <div>
              <div class="price">{{ "{:,}".format(t.price) }}đ</div>
              <div class="stock">Bản quyền chính chủ</div>
            </div>
            <form method="POST" action="/store/order-smm" onsubmit="return xacNhanSmm(this, ${s.rate_1000})" style="margin-top:8px;">
              <input type="hidden" name="tool_id" value="{{ t.id }}">
              <button type="submit" class="btn btn-gold">Mua Key</button>
            </form>
          </div>
        </div>
        {% endfor %}
      </div>
      {% endif %}
    </div>

    <!-- CÁC KHUNG CHỨC NĂNG PHỤ (NẠP TIỀN, ĐĂNG NHẬP, LỊCH SỬ, YOUTUBE, ĐẶT ĐƠN BUFF) -->
    <div id="nap_box" class="panel-box" style="margin-bottom:24px;">
      {% if user %}
      <div class="card" style="max-width:480px; margin:0 auto; text-align:center;">
        <h3 style="margin-bottom:8px;">NẠP TIỀN TỰ ĐỘNG VIETQR (Cộng sau 5 giây)</h3>
        <img src="https://img.vietqr.io/image/{{ bank_id }}-{{ bank_acc }}-compact2.png?addInfo=HHCC{{ user.id }}&accountName={{ bank_name }}" style="width:220px; border-radius:10px; margin:10px auto; display:block;" alt="QR">
        <p style="color:#ffffff;">Ngân hàng: <b>{{ bank_id }}</b> — STK: <b style="color:#facc15;">{{ bank_acc }}</b></p>
        <p style="color:#ffffff;">Nội dung chuyển khoản: <span class="badge" style="font-size:15px; color:#facc15;">HHCC{{ user.id }}</span></p>
      </div>
      {% endif %}
    </div>

    <div id="auth_box" class="panel-box" style="margin-bottom:24px;">
      <div class="product-grid" style="max-width:700px; margin:0 auto;">
        <div class="card">
          <h3 style="margin-bottom:10px;">Đăng Nhập</h3>
          <form method="POST" action="/store/login">
            <input type="text" name="username" placeholder="Tên đăng nhập" required>
            <input type="password" name="password" placeholder="Mật khẩu" required>
            <button type="submit" class="btn btn-gold" style="width:100%; justify-content:center;">Đăng Nhập</button>
          </form>
        </div>
        <div class="card">
          <h3 style="margin-bottom:10px;">Đăng Ký Tài Khoản</h3>
          <form method="POST" action="/store/register">
            <input type="text" name="username" placeholder="Tên đăng nhập" required>
            <input type="password" name="password" placeholder="Mật khẩu" required>
            <button type="submit" class="btn btn-outline" style="width:100%; justify-content:center;">Tạo Tài Khoản</button>
          </form>
        </div>
      </div>
    </div>

    <div id="youtube_box" class="panel-box" style="margin-bottom:24px;">
      <div class="section-bar"><h2>Video Hướng Dẫn Từ Kênh @hhcclin</h2></div>
      <div class="product-grid">
        {% for v in videos %}
        <div class="card">
          <div class="yt-box"><iframe src="https://youtube.com{{ v.youtube_id }}" allowfullscreen></iframe></div>
          <h4>{{ v.title }}</h4>
        </div>
        {% else %}
        <div class="card"><h4>Kênh YouTube Chính Thức: @hhcclin</h4><p>Xem hướng dẫn sử dụng Tool và thủ thuật MMO mới nhất.</p></div>
        {% endfor %}
      </div>
    </div>

    {% if user %}
    <div id="history_box" class="panel-box" style="margin-bottom:24px;">
      <div class="section-bar"><h2>Lịch Sử Đơn Hàng & Tài Nguyên Đã Mua</h2></div>
      <table>
        <thead><tr><th>Mã</th><th>Loại</th><th>Tên Gói</th><th>Tổng Tiền</th><th>Dữ Liệu / Trạng Thái</th></tr></thead>
        <tbody>
          {% for o in orders %}
          <tr>
            <td>#{{ o.id }}</td>
            <td>{{ o.category }}</td>
            <td>{{ o.item_name }} (x{{ o.quantity }})</td>
            <td style="color:#facc15; font-weight:700;">{{ "{:,}".format(o.total_price) }}đ</td>
            <td><code style="color:#4ade80;">{{ o.result_data }}</code></td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>
    {% endif %}

    <!-- KHU VỰC DANH SÁCH TÀI NGUYÊN & DỊCH VỤ THEO SIDEBAR -->
    <div class="section-bar">
      <div>
        <h2 id="current-title">Kho Tài Nguyên & Dịch Vụ</h2>
        <span id="product-count" style="font-size:12px; color:#94a3b8;"></span>
      </div>
      <input type="text" id="search-input" class="search-box" placeholder="Tìm nhanh gói tài nguyên..." onkeyup="filterProducts()">
    </div>
    <div class="product-grid" id="product-grid"></div>
  </main>
</div>

<script>
// Tự động vẽ Logo Vương Miện Vàng Kim sắc nét lên thanh Tab trình duyệt
(function() {
  const c = document.createElement('canvas');
  c.width = 64; c.height = 64;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#09111e';
  ctx.beginPath(); ctx.roundRect(0, 0, 64, 64, 14); ctx.fill();
  ctx.fillStyle = '#eab308';
  ctx.beginPath();
  ctx.moveTo(12, 46); ctx.lineTo(52, 46); ctx.lineTo(56, 22);
  ctx.lineTo(42, 32); ctx.lineTo(32, 14); ctx.lineTo(22, 32);
  ctx.lineTo(8, 22); ctx.closePath(); ctx.fill();
  ctx.fillRect(14, 50, 36, 4);
  let link = document.querySelector("link[rel~='icon']") || document.createElement('link');
  link.rel = 'icon'; link.type = 'image/png'; link.href = c.toDataURL('image/png');
  document.head.appendChild(link);
})();

const VIA_PRODUCTS = {{ via_products | tojson }};
const SMM_SERVICES = {{ smm_services | tojson }};
let CURRENT_LIST = [];

const LOGOS = {
  tiktok: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-5.2 1.74 2.89 2.89 0 0 1 2.31-4.64 2.93 2.93 0 0 1 .88.13V9.4a6.84 6.84 0 0 0-1-.05A6.33 6.33 0 0 0 5 20.1a6.34 6.34 0 0 0 10.86-4.43v-7a8.16 8.16 0 0 0 4.77 1.52v-3.4a4.85 4.85 0 0 1-1-.1z"/></svg>`,
  facebook: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2.04c-5.5 0-10 4.49-10 10.02 0 5 3.66 9.15 8.44 9.9v-7H7.9v-2.9h2.54V9.85c0-2.51 1.49-3.89 3.78-3.89 1.09 0 2.23.19 2.23.19v2.47h-1.26c-1.24 0-1.63.77-1.63 1.56v1.88h2.78l-.45 2.9h-2.33v7a10 10 0 0 0 8.44-9.9c0-5.53-4.5-10.02-10-10.02z"/></svg>`,
  youtube: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>`,
  instagram: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7.8 2h8.4C19.4 2 22 4.6 22 7.8v8.4a5.8 5.8 0 0 1-5.8 5.8H7.8C4.6 22 2 19.4 2 16.2V7.8A5.8 5.8 0 0 1 7.8 2m-.2 2A3.6 3.6 0 0 0 4 7.6v8.8C4 18.39 5.61 20 7.6 20h8.8a3.6 3.6 0 0 0 3.6-3.6V7.6C20 5.61 18.39 4 16.4 4H7.6m9.65 1.5a1.25 1.25 0 0 1 1.25 1.25A1.25 1.25 0 0 1 17.25 8 1.25 1.25 0 0 1 16 6.75a1.25 1.25 0 0 1 1.25-1.25M12 7a5 5 0 0 1 5 5 5 5 0 0 1-5 5 5 5 0 0 1-5-5 5 5 0 0 1 5-5m0 2a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3z"/></svg>`,
  google: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12.48 10.92v3.28h7.84c-.24 1.84-.853 3.187-1.787 4.133-1.147 1.147-2.933 2.4-6.053 2.4-4.827 0-8.6-3.893-8.6-8.72s3.773-8.72 8.6-8.72c2.6 0 4.507 1.027 5.907 2.347l2.307-2.307C18.747 1.44 16.133 0 12.48 0 5.867 0 .307 5.387.307 12s5.56 12 12.173 12c3.573 0 6.267-1.173 8.373-3.36 2.16-2.16 2.84-5.213 2.84-7.667 0-.76-.053-1.467-.173-2.053H12.48z"/></svg>`,
  shopee: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a4 4 0 0 0-4 4H4a1 1 0 0 0-1 1v13a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V7a1 1 0 0 0-1-1h-4a4 4 0 0 0-4-4zm0 2a2 2 0 0 1 2 2h-4a2 2 0 0 1 2-2z"/></svg>`,
  proxy: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>`,
  tools: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>`
};

function openPanel(id) {
  document.querySelectorAll('.panel-box').forEach(p => {
    if (p.id === id) p.classList.toggle('active');
    else p.classList.remove('active');
  });
}

function showLocalTools() {
  const el = document.getElementById('local-tools-grid');
  if (el) el.scrollIntoView({ behavior: 'smooth' });
  else openPanel('auth_box');
}

function buildSidebar() {
  const tree = {
    "1. BUFF TƯƠNG TÁC": [
      { name: "Buff TikTok (Tim, Follow, View)", icon: LOGOS.tiktok, type: "smm", key: "tiktok" },
      { name: "Buff Facebook (Like, Sub, Page)", icon: LOGOS.facebook, type: "smm", key: "facebook" },
      { name: "Buff YouTube (Sub, View, Giờ)", icon: LOGOS.youtube, type: "smm", key: "youtube" },
      { name: "Buff Instagram & Threads", icon: LOGOS.instagram, type: "smm", key: "instagram" },
      { name: "Buff Shopee & Sàn TMĐT", icon: LOGOS.shopee, type: "smm", key: "shopee" }
    ],
    "2. TÀI NGUYÊN": [
      { name: "Kênh & Clone TikTok", icon: LOGOS.tiktok, type: "via", key: "tiktok" },
      { name: "Fanpage, Group & VIA Facebook", icon: LOGOS.facebook, type: "via", key: "fb" },
      { name: "Kênh YouTube Cổ & BKT", icon: LOGOS.youtube, type: "via", key: "youtube" },
      { name: "Tài Khoản Instagram & Threads", icon: LOGOS.instagram, type: "via", key: "ig" },
      { name: "Gmail, Hotmail & Outlook", icon: LOGOS.google, type: "via", key: "mail" }
    ],
    "3. PROXY": [
      { name: "Proxy Tĩnh & Proxy Xoay", icon: LOGOS.proxy, type: "proxy", key: "proxy" }
    ],
    "4. TOOLS": [
      { name: "Tool TikTok, Telegram & AI", icon: LOGOS.tools, type: "tools", key: "tools" }
    ]
  };

  const sb = document.getElementById("sidebar");
  sb.innerHTML = "";
  for (const [grp, items] of Object.entries(tree)) {
    const t = document.createElement("div");
    t.className = "group-title";
    t.textContent = grp;
    sb.appendChild(t);

    items.forEach(it => {
      const div = document.createElement("div");
      div.className = "menu-item";
      div.innerHTML = `<div class="menu-left">${it.icon}<span>${it.name}</span></div><span class="arrow">›</span>`;
      div.onclick = () => {
        document.querySelectorAll(".menu-item").forEach(m => m.classList.remove("active"));
        div.classList.add("active");
        selectMenu(it);
      };
      sb.appendChild(div);
    });
  }
}

function selectMenu(it) {
  document.getElementById("current-title").textContent = it.name;
  const grid = document.getElementById("product-grid");

  if (it.type === "smm" || it.type === "proxy") {
    const list = SMM_SERVICES.filter(s => (s.category + " " + s.name).toLowerCase().includes(it.key));
    const finalSmm = list.length ? list : (it.type === "proxy" ? [] : SMM_SERVICES.slice(0, 30));
    document.getElementById("product-count").textContent = `${finalSmm.length} gói sẵn sàng`;
    if (!finalSmm.length) {
      grid.innerHTML = `<p style="color:#94a3b8;">Đang đồng bộ danh sách Proxy từ hệ thống...</p>`;
      return;
    }
    grid.innerHTML = finalSmm.map(s => `
      <div class="card">
        <div>
          <h4>${s.name}</h4>
          <p>Danh mục: ${s.category} • Tối thiểu: ${s.min} — Tối đa: ${s.max}</p>
        </div>
        <form method="POST" action="/store/order-smm" onsubmit="return xacNhanSmm(this, ${s.rate_1000})" style="margin-top:8px;">
          <input type="hidden" name="service_id" value="${s.service}|${s.rate_1000}|${s.name.replace(/"/g, '&quot;')}">
          <input type="text" name="link" placeholder="${it.type === 'proxy' ? 'Nhập ghi chú / vị trí IP hoặc email nhận Proxy...' : 'Dán link video / kênh cần buff...'}" required>
          <div style="display:flex; gap:8px; align-items:center;">
            <input type="number" name="quantity" value="${s.min}" min="${s.min}" max="${s.max}" oninput="tinhTienLive(this, ${s.rate_1000})" style="width:95px; margin:0;" required>
            <div class="price tong-tien-live" style="flex:1; text-align:right;">${Math.max(100, Math.ceil((s.rate_1000 / 1000) * s.min / 100) * 100).toLocaleString('vi-VN')}đ</div>
            <button type="submit" class="btn btn-gold">Đặt Đơn</button>
          </div>
        </form>
      </div>
    `).join("");
    return;
  }


  let filtered = [];
  if (it.type === "proxy") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().match(/proxy|vpn/));
  } else if (it.type === "tools") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().match(/capcut|canva|gpt|ai|kaspersky|steam/));
  } else if (it.key === "tiktok") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().match(/tiktok|bc /));
  } else if (it.key === "youtube") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().includes("youtube"));
  } else if (it.key === "ig") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().match(/instagram|thread/));
  } else if (it.key === "mail") {
    filtered = VIA_PRODUCTS.filter(p => (p.category + " " + p.name).toLowerCase().match(/mail|gmail|hotmail|outlook/));
  } else {
    filtered = VIA_PRODUCTS.filter(p => !(p.category + " " + p.name).toLowerCase().match(/tiktok|youtube|proxy|vpn|capcut|canva|gpt|mail/));
  }

  CURRENT_LIST = filtered;
  renderViaCards(filtered);
}

function renderViaCards(list) {
  document.getElementById("product-count").textContent = `${list.length} gói đang sẵn hàng`;
  const grid = document.getElementById("product-grid");
  if (!list.length) {
    grid.innerHTML = `<p style="color:#94a3b8;">Hiện mục này đang cập nhật thêm số lượng từ kho đối tác.</p>`;
    return;
  }
  grid.innerHTML = list.map(p => `
    <div class="card">
      <div>
        <h4>${p.name}</h4>
        <p>${p.desc || p.category}</p>
      </div>
      <div class="card-footer">
        <div>
          <div class="price">${Number(p.price).toLocaleString('vi-VN')}đ</div>
          <div class="stock">Sẵn kho: ${Number(p.stock).toLocaleString('vi-VN')}</div>
        </div>
        <form method="POST" action="/store/buy-via" onsubmit="return xacNhanVia(this, ${p.price})" style="display:flex; gap:6px; align-items:center;">
          <input type="hidden" name="via_id" value="${p.id}">
          <input type="hidden" name="via_name" value="${p.name.replace(/"/g, '&quot;')}">
          <input type="hidden" name="via_price" value="${p.price}">
          <input type="number" name="amount" value="1" min="1" max="${p.stock}" style="width:65px; margin:0; padding:6px;">
          <button type="submit" class="btn btn-gold">Mua</button>
        </form>
      </div>
    </div>
  `).join("");
}

function filterProducts() {
  const q = document.getElementById("search-input").value.toLowerCase();
  if (!q) return renderViaCards(CURRENT_LIST);
  renderViaCards(VIA_PRODUCTS.filter(p => (p.name + " " + p.category).toLowerCase().includes(q)));
}

buildSidebar();
selectMenu({ name: "Kênh & Clone TikTok", type: "via", key: "tiktok" });
function xacNhanVia(form, donGia) {
  const ten = form.querySelector('input[name="via_name"]').value;
  const sl = Number(form.querySelector('input[name="amount"]').value || 1);
  const tong = (donGia * sl).toLocaleString('vi-VN');
  return confirm(`XÁC NHẬN MUA TÀI NGUYÊN:\n\n• Gói: ${ten}\n• Số lượng: ${sl}\n• Tổng thanh toán: ${tong}đ\n\nBấm OK để mua ngay!`);
}

function xacNhanSmm(form, gia1k) {
  const sl = Number(form.querySelector('input[name="quantity"]').value || 1);
  const tong = Math.max(100, Math.ceil((gia1k / 1000) * sl)).toLocaleString('vi-VN');
  return confirm(`XÁC NHẬN ĐẶT ĐƠN BUFF:\n\n• Số lượng: ${sl}\n• Tổng thanh toán: ${tong}đ\n\nBấm OK để tạo đơn ngay!`);
}
function tinhTienLive(inputEl, rate1000) {
  const sl = Math.max(1, Number(inputEl.value || 0));
  const tong = Math.max(100, Math.ceil(((rate1000 / 1000) * sl) / 100) * 100);
  inputEl.parentElement.querySelector('.tong-tien-live').textContent = tong.toLocaleString('vi-VN') + 'đ';
}

</script>
</body>
</html>
"""

def render_trang_chu_hhcc(msg=""):
    if not msg:
        msg = request.args.get("msg", "")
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
        return redirect("/?msg=" + urllib.parse.quote("🎉 Mua thành công! Xem tài nguyên trong mục 'Lịch Sử'."))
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
        return render_trang_chu_hhcc("⚠️ Kho Key tạm hết! Vui lòng nhắn @linhhcc để nạp thêm.")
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
    return render_trang_chu_hhcc("🎉 Mua Tool thành công! Xem Key trong mục 'Lịch Sử'.")

@store_bp.route("/store/buy-via", methods=["POST"])
def route_buy_via():
    if not session.get("user_id"):
        return redirect("/?msg=" + urllib.parse.quote("🎉 Mua thành công! Xem tài nguyên trong mục 'Lịch Sử'."))
    via_id = request.form.get("via_id")
    via_name = request.form.get("via_name")
    unit_price = int(request.form.get("via_price", 0))
    amount = max(1, int(request.form.get("amount", 1)))
    total = unit_price * amount
    moi = db.cap_nhat_so_du(session["user_id"], -total)
    if moi is None:
        return render_trang_chu_hhcc("❌ Số dư ví không đủ! Vui lòng bấm 'Nạp Tiền' để nạp thêm.")
    params = urllib.parse.urlencode({
        "action": "buyProduct",
        "api_key": VIA_API_KEY,
        "id": via_id,
        "amount": amount,
    })
    url = "https://" + f"muabanvia.org/api/buy_product?{params}"
    try:
        req = urllib.request.Request(
            url,
            data=params.encode("utf-8"),
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw_body = resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as http_err:
            raw_body = http_err.read().decode("utf-8", errors="ignore")

        res = json.loads(raw_body)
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
            return render_trang_chu_hhcc("🎉 Mua thành công! Xem tài nguyên trong mục 'Lịch Sử'.")
        else:
            db.cap_nhat_so_du(session["user_id"], total)
            return render_trang_chu_hhcc(f"❌ Kho báo: {res.get('msg', raw_body[:150])}")
    except Exception as e:
        db.cap_nhat_so_du(session["user_id"], total)
        return render_trang_chu_hhcc(f"❌ Lỗi kết nối kho: {e}")

@store_bp.route("/store/order-smm", methods=["POST"])
def route_order_smm():
    if not session.get("user_id"):
        return redirect("/?msg=" + urllib.parse.quote("🎉 Mua thành công! Xem tài nguyên trong mục 'Lịch Sử'."))
    raw = request.form.get("service_id", "").split("|")
    if len(raw) < 3:
        return render_trang_chu_hhcc("❌ Dịch vụ không hợp lệ!")
    srv_id, rate_1000, srv_name = raw[0], int(raw[1]), raw[2]
    link = request.form.get("link", "").strip()
    qty = max(1, int(request.form.get("quantity", 1)))
    total = max(100, int(math.ceil((rate_1000 / 1000.0) * qty)))
    moi = db.cap_nhat_so_du(session["user_id"], -total)
    if moi is None:
        return render_trang_chu_hhcc("❌ Số dư ví không đủ! Vui lòng nạp thêm tiền.")
    url = "https://" + "tangmatlive.org/api/v2"
    payload = urllib.parse.urlencode({"key": SMM_API_KEY, "action": "add", "service": srv_id, "link": link, "quantity": qty}).encode("utf-8")
    try:
        req = urllib.request.Request(url, data=payload, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        if "order" in res:
            conn = db.get_conn()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO orders (user_id, category, item_name, quantity, total_price, result_data) VALUES (%s, %s, %s, %s, %s, %s);",
                (session["user_id"], "Buff / Proxy", srv_name, qty, total, f"Mã đơn: #{res['order']}")
            )
            conn.commit()
            cur.close()
            conn.close()
            return render_trang_chu_hhcc(f"🚀 Tạo đơn thành công! Mã theo dõi: #{res['order']}")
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
                (request.form.get("name"), request.form.get("desc"), int(request.form.get("price", 0)), request.form.get("keys", ""), request.form.get("download_url", ""))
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
            msg = f"✅ Đã cập nhật {amt:,}đ cho {uname}!"
    cur.close()
    conn.close()
    return f"""
    <html><head><meta charset="UTF-8"><title>Admin HHCC.SPACE</title></head>
    <body style="background:#09111e;color:#f8fafc;font-family:sans-serif;padding:24px;max-width:650px;margin:auto;">
      <h2 style="color:#eab308;">👑 QUẢN TRỊ CỬA HÀNG HHCC.SPACE</h2>
      <p style="color:#4ade80;">{msg}</p>
      <hr style="border-color:#1e3252;margin:16px 0;">
      <h3>1. Thêm Gói Tool TikTok / Telegram Bản Quyền</h3>
      <form method="POST">
        <input type="hidden" name="act" value="add_tool">
        <input name="name" placeholder="Tên Tool (VD: Tool Auto TikTok Pro 1 Tháng)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="desc" placeholder="Mô tả ngắn gọn" style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="price" type="number" placeholder="Giá bán (VNĐ)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="download_url" placeholder="Link tải phần mềm (Google Drive)" style="width:100%;padding:8px;margin:4px 0;"><br>
        <textarea name="keys" rows="4" placeholder="Danh sách Key (Mỗi dòng 1 Key)" style="width:100%;padding:8px;margin:4px 0;"></textarea><br>
        <button type="submit" style="background:#eab308;color:#000;font-weight:bold;padding:10px 16px;border:none;border-radius:6px;cursor:pointer;">🎬 Đăng Video</button>
      </form>
      <hr style="border-color:#1e3252;margin:16px 0;">
      <h3>3. Cộng / Trừ Tiền Thủ Công Cho Khách</h3>
      <form method="POST">
        <input type="hidden" name="act" value="add_balance">
        <input name="username" placeholder="Tên đăng nhập khách" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <input name="amount" type="number" placeholder="Số tiền cộng (nhập số âm để trừ)" required style="width:100%;padding:8px;margin:4px 0;"><br>
        <button type="submit" style="background:#eab308;color:#000;font-weight:bold;padding:10px 16px;border:none;border-radius:6px;cursor:pointer;">💰 Cập Nhật Số Dư</button>
      </form>
    </body></html>
    """
