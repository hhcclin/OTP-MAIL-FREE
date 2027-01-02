import csv
import email
from email.header import decode_header
import hashlib
import imaplib
import io
import os
import random
import re
import threading
import time
from datetime import datetime
from urllib.parse import quote
from flask import Flask, request, render_template_string, Response

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "hhcc_secret_key_2027")
import database_hhcc
import store_hhcc
database_hhcc.init_db()
app.register_blueprint(store_hhcc.store_bp)

# ==============================================================================
# CẤU HÌNH HỆ THỐNG (Ưu tiên lấy từ biến môi trường trên Render/Koyeb)
# ==============================================================================
GMAIL_GOC = os.environ.get("GMAIL_GOC", "hhcclin@gmail.com")
MAT_KHAU_APP = os.environ.get("MAT_KHAU_APP", "ukzc owsg kpmr fusj")
SECRET_KEY = os.environ.get("SECRET_KEY", "khoa_bi_mat_hhcc_2026")
ADMIN_KEY = os.environ.get("ADMIN_KEY", "admin_linhhcc_999")  # Mật khẩu vào trang /admin
CAC_TEN_MIEN = ["okev79.com", "hhcc.space"]
IMAP_HOST = "imap." + "gmail.com"

# Bộ nhớ đệm (Cache) lưu thư để tránh quá tải kết nối Gmail IMAP
MAIL_CACHE = {}  # { "email@domain.com": [list_of_mails] }
CACHE_LOCK = threading.Lock()
PROCESSED_IDS = set()

# Thống kê hành vi nền tảng (Chỉ đếm số lượng, không lưu nội dung nhạy cảm)
PLATFORM_STATS = {
    "TikTok": 0,
    "Facebook": 0,
    "Google": 0,
    "Telegram": 0,
    "Khác": 0
}
LEADS_FILE = "khach_hang_leads.csv"

def tao_token(email_str):
    return hashlib.md5(f"{email_str.lower()}:{SECRET_KEY}".encode()).hexdigest()[:12]

def tao_email_ngau_nhien(domain=None):
    if domain not in CAC_TEN_MIEN:
        domain = random.choice(CAC_TEN_MIEN)
    ho = ["nguyen", "tran", "le", "pham", "hoang", "vu", "dang", "bui", "do", "ngo"]
    ten = ["minh", "anh", "linh", "nam", "huy", "thao", "trang", "tuan", "dung", "khanh", "vy", "dat"]
    so = random.randint(100, 9999)
    return f"{random.choice(ho)}{random.choice(ten)}{so}@{domain}"

def giai_ma_tieu_de(raw_subject):
    if not raw_subject:
        return "Không có tiêu đề"
    decoded_parts = decode_header(raw_subject)
    subject = ""
    for part, encoding in decoded_parts:
        if isinstance(part, bytes):
            subject += part.decode(encoding or "utf-8", errors="ignore")
        else:
            subject += str(part)
    return subject

def phan_loai_nen_tang(subject, sender):
    text = f"{subject} {sender}".lower()
    if "tiktok" in text:
        return "TikTok"
    elif "facebook" in text or "meta" in text:
        return "Facebook"
    elif "google" in text:
        return "Google"
    elif "telegram" in text:
        return "Telegram"
    return "Khác"

# ==============================================================================
# TIẾN TRÌNH CHẠY NGẦM ĐỌC GMAIL (1 LUỒNG DUY NHẤT - CHỐNG KHÓA IMAP)
# ==============================================================================
def worker_quet_gmail():
    while True:
        try:
            if "DÁN_MẬT_KHẨU" not in MAT_KHAU_APP:
                mail = imaplib.IMAP4_SSL(IMAP_HOST)
                mail.login(GMAIL_GOC, MAT_KHAU_APP.replace(" ", ""))
                mail.select("inbox")

                _, data = mail.search(None, "ALL")
                ids = data[0].split()

                # Chỉ quét 25 thư gần nhất để tối ưu tốc độ
                for mail_id in ids[-25:]:
                    if mail_id in PROCESSED_IDS:
                        continue

                    _, msg_data = mail.fetch(mail_id, "(RFC822)")
                    msg = email.message_from_bytes(msg_data[0][1])

                    to_addr = str(msg.get("To", "")).lower()
                    # Trích xuất địa chỉ email người nhận
                    match_to = re.search(r"[\w\.-]+@[\w\.-]+", to_addr)
                    target_email = match_to.group(0) if match_to else ""

                    subject = giai_ma_tieu_de(msg.get("Subject"))
                    sender = giai_ma_tieu_de(msg.get("From"))
                    date_str = msg.get("Date", "")

                    text_body, html_body = "", ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            ctype = part.get_content_type()
                            if "attachment" in str(part.get("Content-Disposition")):
                                continue
                            payload = part.get_payload(decode=True)
                            if not payload:
                                continue
                            decoded = payload.decode(errors="ignore")
                            if ctype == "text/plain" and not text_body:
                                text_body = decoded
                            elif ctype == "text/html" and not html_body:
                                html_body = decoded
                    else:
                        payload = msg.get_payload(decode=True)
                        if payload:
                            decoded = payload.decode(errors="ignore")
                            if msg.get_content_type() == "text/html":
                                html_body = decoded
                            else:
                                text_body = decoded

                    nguon_otp = text_body if text_body else re.sub(r"<[^>]+>", " ", html_body)
                    otp_match = re.search(r"(?<!#)\b(\d{6})\b", nguon_otp)
                    otp_code = otp_match.group(1) if otp_match else None

                    nen_tang = phan_loai_nen_tang(subject, sender)

                    with CACHE_LOCK:
                        PLATFORM_STATS[nen_tang] = PLATFORM_STATS.get(nen_tang, 0) + 1
                        if target_email:
                            if target_email not in MAIL_CACHE:
                                MAIL_CACHE[target_email] = []
                            MAIL_CACHE[target_email].insert(0, {
                                "subject": subject,
                                "sender": sender,
                                "date": date_str,
                                "otp": otp_code,
                                "platform": nen_tang,
                                "is_html": bool(html_body),
                                "content": html_body if html_body else text_body,
                                "timestamp": time.time()
                            })
                            # Giữ tối đa 5 thư mỗi email
                            MAIL_CACHE[target_email] = MAIL_CACHE[target_email][:5]

                    PROCESSED_IDS.add(mail_id)

                mail.logout()
        except Exception as e:
            print(f"[Worker IMAP] Đang chờ kết nối lại: {e}")

        # Dọn dẹp thư cũ quá 60 phút trong Cache
        now = time.time()
        with CACHE_LOCK:
            for k in list(MAIL_CACHE.keys()):
                MAIL_CACHE[k] = [m for m in MAIL_CACHE[k] if now - m["timestamp"] < 3600]
                if not MAIL_CACHE[k]:
                    del MAIL_CACHE[k]

        time.sleep(4)

# Khởi chạy luồng nền ngay khi mở web
threading.Thread(target=worker_quet_gmail, daemon=True).start()

# ==============================================================================
# GIAO DIỆN TRANG CHỦ CÔNG KHAI + PHỄU THU KHÁCH HÀNG
# ==============================================================================
HOME_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hệ Thống Email Tạm Thời & Nhận OTP Siêu Tốc</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; }
        .container { max-width: 720px; margin: 0 auto; }
        .card { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 24px; margin-bottom: 20px; box-shadow: 0 4px 20px rgba(0,0,0,0.3); }
        h1 { font-size: 22px; margin: 0 0 8px 0; color: #38bdf8; }
        p.sub { color: #94a3b8; font-size: 14px; margin: 0 0 20px 0; }
        .row { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
        select, input[type="text"] { background: #0f172a; border: 1px solid #475569; color: #fff; padding: 12px 14px; border-radius: 8px; font-size: 15px; flex: 1; }
        .btn { background: #2563eb; color: #fff; border: none; padding: 12px 20px; border-radius: 8px; font-weight: 600; cursor: pointer; font-size: 15px; text-decoration: none; display: inline-block; text-align: center; }
        .btn:hover { background: #1d4ed8; }
        .btn-green { background: #16a34a; }
        .btn-green:hover { background: #15803d; }
        .result-box { background: #0f172a; border: 1px dashed #38bdf8; padding: 16px; border-radius: 10px; margin-top: 16px; }
        .lead-banner { background: linear-gradient(135deg, #1e3a8a, #312e81); border: 1px solid #4f46e5; }
        .badge { background: #38bdf8; color: #0f172a; font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 99px; text-transform: uppercase; }
        .footer { text-align: center; font-size: 12px; color: #64748b; margin-top: 30px; }
    </style>
</head>
<body>
<div class="container">
    <div style="display: flex; gap: 14px; margin-bottom: 16px; flex-wrap: wrap;">
        <a href="/" style="color: #38bdf8; text-decoration: none; font-weight: 700; font-size: 14px;">⚡ Tạo Mail OTP</a>
        <a href="/tool-tiktok" style="color: #94a3b8; text-decoration: none; font-weight: 600; font-size: 14px;">🎵 Tool Auto TikTok</a>
        <a href="/tool-telegram" style="color: #94a3b8; text-decoration: none; font-weight: 600; font-size: 14px;">✈️ Tool Auto Telegram</a>
    </div>
    <div class="card">
        <h1>⚡ Tạo Email Miễn Phí Nhận Mã OTP Tự Động</h1>

        <form method="GET" action="/">
            <div class="row">
                <select name="domain">
                    {% for d in domains %}
                        <option value="{{ d }}" {% if d == selected_domain %}selected{% endif %}>@{{ d }}</option>
                    {% endfor %}
                </select>
                <button type="submit" class="btn">🎲 Tạo Email Mới Ngay</button>
            </div>
        </form>

        <div class="result-box">
            <div style="font-size: 12px; color: #94a3b8; margin-bottom: 6px;">ĐỊA CHỈ EMAIL CỦA BẠN:</div>
            <div class="row" style="margin-bottom: 10px;">
                <input type="text" id="gen-email" value="{{ email_moi }}" readonly>
                <button type="button" class="btn btn-green" onclick="copyText('gen-email', this)">📋 Copy Email</button>
            </div>

            <div style="font-size: 12px; color: #94a3b8; margin-bottom: 6px;">LINK ĐỌC THƯ NHANH (Dùng cho Tool / Chia sẻ):</div>
            <div class="row" style="margin-bottom: 12px;">
                <input type="text" id="gen-link" value="{{ fast_link }}" readonly>
                <button type="button" class="btn" onclick="copyText('gen-link', this)">🔗 Copy Link</button>
            </div>

            <a href="{{ fast_link }}" target="_blank" class="btn btn-green" style="width: 100%; box-sizing: border-box;">📬 Mở Hộp Thư Chờ Mã OTP</a>
        </div>
    </div>

        {% if lead_msg %}
            <div style="background: #16a34a; color: #fff; padding: 14px; border-radius: 8px; font-weight: 600;">{{ lead_msg | safe }}</div>
        {% else %}
            <form method="POST" action="/dang-ky-dung-thu">
                <div class="row" style="margin-bottom: 0;">
                    <input type="text" name="contact" placeholder="Nhập SĐT Zalo, @Telegram hoặc Email..." required>
                    <input type="text" name="need" placeholder="Nhu cầu (VD: Auto TikTok, Reg nick...)">
                    <button type="submit" class="btn btn-green">🎁 Nhận Ngay</button>
                </div>
            </form>
        {% endif %}

        <!-- THÔNG TIN LIÊN HỆ LUÔN HIỂN THỊ CỐ ĐỊNH -->
        <div style="margin-top: 14px; padding-top: 12px; border-top: 1px dashed rgba(255,255,255,0.25); font-size: 13px; color: #e2e8f0; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
            <span>💬 Hỗ trợ & Kích hoạt bản quyền sau khi hết hạn dùng thử:</span>
            <div>
                <a href="https://t.me/linhhcc" target="_blank" style="background: #0284c7; color: #fff; padding: 5px 10px; border-radius: 6px; text-decoration: none; font-weight: 700; margin-right: 6px;">✈️ Telegram: @linhhcc</a>
                <a href="https://id.zalo.me/account/login?continue=http%3A%2F%2Fzalo.me%2F0787789195" target="_blank" style="background: #2563eb; color: #fff; padding: 5px 10px; border-radius: 6px; text-decoration: none; font-weight: 700;">📞 Zalo: 0787789195</a>
            </div>
        </div>
    </div>

    <div class="footer">
        ⚡ Địa chỉ email & link hộp thư <b>fast-login</b> có thể sử dụng lâu dài trong suốt thời hạn hoạt động của tên miền (tối đa 1 năm).<br>
        🔒 Khuyến nghị chỉ sử dụng cho mục đích đăng ký tài khoản mạng xã hội, nhận mã OTP và kiểm thử phần mềm.
    </div>

<script>
function copyText(id, btn) {
    const el = document.getElementById(id);
    el.select();
    navigator.clipboard.writeText(el.value);
    const old = btn.innerText;
    btn.innerText = "✅ Đã Copy!";
    setTimeout(() => btn.innerText = old, 1500);
}
</script>
</body>
</html>
"""

@app.route("/")
def home():
      if "hhcc.space" in request.host.lower():
           return store_hhcc.render_trang_chu_hhcc()
    domain = request.args.get("domain", CAC_TEN_MIEN[0])
    email_moi = tao_email_ngau_nhien(domain)
    token = tao_token(email_moi)
    base_url = request.host_url.rstrip("/")
    fast_link = f"{base_url}/fast-login/?acc={quote(email_moi)}&token={token}"
    return render_template_string(
        HOME_HTML,
        domains=CAC_TEN_MIEN,
        selected_domain=domain,
        email_moi=email_moi,
        fast_link=fast_link,
        lead_msg=None
    )

@app.route("/dang-ky-dung-thu", methods=["POST"])
def dang_ky_dung_thu():
    contact = request.form.get("contact", "").strip()
    need = request.form.get("need", "").strip()
    if contact:
        file_exists = os.path.exists(LEADS_FILE)
        with open(LEADS_FILE, "a", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["Thời Gian", "Thông Tin Liên Hệ (Zalo/Tele/Mail)", "Nhu Cầu Quan Tâm", "IP Khách"])
            writer.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), contact, need, request.remote_addr])

    link_1 = os.environ.get("DOWNLOAD_URL_1", "#")
    link_2 = os.environ.get("DOWNLOAD_URL_2", "#")

    email_moi = tao_email_ngau_nhien()
    token = tao_token(email_moi)
    base_url = request.host_url.rstrip("/")
    fast_link = f"{base_url}/fast-login/?acc={quote(email_moi)}&token={token}"

    thong_bao_kem_nut_tai = (
        '<div style="margin-bottom: 12px;">✅ Đã ghi nhận thông tin! Chọn bản dùng thử bạn muốn tải bên dưới:</div>'
        '<div style="display: flex; gap: 10px; flex-wrap: wrap;">'
        f'<a href="{link_1}" target="_blank" style="flex:1; min-width:200px; text-align:center; background:#fff; color:#15803d; padding:10px 14px; border-radius:8px; text-decoration:none; font-weight:800;">⬇️ Tải Tool TikTok Pro</a>'
        f'<a href="{link_2}" target="_blank" style="flex:1; min-width:200px; text-align:center; background:#fef08a; color:#854d0e; padding:10px 14px; border-radius:8px; text-decoration:none; font-weight:800;">⬇️ Tải Tool Telegram Pro</a>'
        '</div>'
    )

    return render_template_string(
        HOME_HTML,
        domains=CAC_TEN_MIEN,
        selected_domain=CAC_TEN_MIEN[0],
        email_moi=email_moi,
        fast_link=fast_link,
        lead_msg=thong_bao_kem_nut_tai
    )

INBOX_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hộp thư: {{ acc }}</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f1f5f9; color: #1e293b; margin: 0; padding: 20px; }
        .container { max-width: 680px; margin: 0 auto; }
        .header { background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 20px; }
        .btn-refresh { background: #2563eb; color: #fff; border: none; padding: 10px 18px; border-radius: 8px; font-weight: 600; cursor: pointer; }
        .mail-card { background: #fff; border-radius: 12px; padding: 20px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
        .otp-box { background: #eff6ff; border: 1px dashed #3b82f6; border-radius: 8px; padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; margin: 12px 0; }
        .otp-code { font-size: 24px; font-weight: 800; letter-spacing: 3px; color: #1d4ed8; }
        .btn-copy { background: #16a34a; color: #fff; border: none; padding: 8px 14px; border-radius: 6px; font-weight: 600; cursor: pointer; }
        .mail-body { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px; overflow-x: auto; font-size: 14px; }
    </style>
</head>
<body>
<div class="container">
    <div class="header">
        <div>
            <div style="font-size: 12px; color: #64748b;">ĐỊA CHỈ HỘP THƯ</div>
            <div style="font-size: 16px; font-weight: 700;">{{ acc }}</div>
        </div>
        <button class="btn-refresh" onclick="location.reload()">🔄 Làm mới thư</button>
    </div>
    {% for item in thu %}
        <div class="mail-card">
            <div style="font-size: 17px; font-weight: 700;">{{ item.subject }}</div>
            <div style="font-size: 13px; color: #64748b; margin-top: 4px;">Từ: {{ item.sender }} &bull; {{ item.date }}</div>
            {% if item.otp %}
            <div class="otp-box">
                <div>
                    <div style="font-size: 11px; font-weight: 600; color: #3b82f6;">MÃ XÁC MINH (OTP)</div>
                    <div class="otp-code">{{ item.otp }}</div>
                </div>
                <button class="btn-copy" onclick="navigator.clipboard.writeText('{{ item.otp }}'); this.innerText='✅ Đã copy!'">📋 Copy mã</button>
            </div>
            {% endif %}
            <div class="mail-body">
                {% if item.is_html %}{{ item.content | safe }}{% else %}<pre style="white-space: pre-wrap; margin: 0;">{{ item.content }}</pre>{% endif %}
            </div>
        </div>
    {% else %}
        <div style="text-align:center; background:#fff; padding:40px; border-radius:12px; color:#64748b;">
            <h3>📭 Chưa có thư nào gửi tới địa chỉ này</h3>
            <p>Hệ thống tự động quét mỗi 4 giây. Hãy bấm <b>Làm mới thư</b> sau khi gửi mã nhé!</p>
        </div>
    {% endfor %}
</div>
</body>
</html>
"""

@app.route("/fast-login/")
def fast_login():
    acc = request.args.get("acc", "").strip().lower()
    token = request.args.get("token", "").strip()
    if not acc or token != tao_token(acc):
        return "❌ Đường dẫn không hợp lệ!", 403

    with CACHE_LOCK:
        thu = list(MAIL_CACHE.get(acc, []))
    return render_template_string(INBOX_HTML, acc=acc, thu=thu)

ADMIN_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <title>Admin - Thống Kê & Tệp Khách Hàng</title>
    <style>
        body { font-family: sans-serif; background: #0f172a; color: #f8fafc; padding: 30px; }
        .box { max-width: 700px; margin: 0 auto; background: #1e293b; padding: 24px; border-radius: 12px; }
        table { width: 100%; border-collapse: collapse; margin: 16px 0; }
        th, td { border: 1px solid #334155; padding: 10px; text-align: left; }
        th { background: #0f172a; }
        .btn { background: #16a34a; color: #fff; padding: 10px 16px; text-decoration: none; border-radius: 8px; font-weight: bold; display: inline-block; }
    </style>
</head>
<body>
<div class="box">
    <h2>📊 Thống Kê Nhu Cầu Nền Tảng (Từ Lượt Nhận OTP)</h2>
    <table>
        <tr><th>Nền tảng</th><th>Số lượt nhận mã OTP</th></tr>
        {% for k, v in stats.items() %}
        <tr><td><b>{{ k }}</b></td><td>{{ v }} lượt</td></tr>
        {% endfor %}
    </table>
    <h3>📁 Danh Sách Khách Hàng Đăng Ký Dùng Thử ({{ total_leads }} khách)</h3>
    <a href="/admin/export-csv?key={{ key }}" class="btn">⬇️ Tải File Excel / CSV Khách Hàng</a>
</div>
</body>
</html>
"""

@app.route("/admin")
def admin_panel():
    key = request.args.get("key", "")
    if key != ADMIN_KEY:
        return "403 Forbidden", 403

    total_leads = 0
    if os.path.exists(LEADS_FILE):
        with open(LEADS_FILE, "r", encoding="utf-8-sig") as f:
            total_leads = max(0, sum(1 for _ in f) - 1)

    return render_template_string(ADMIN_HTML, stats=PLATFORM_STATS, total_leads=total_leads, key=key)

@app.route("/admin/export-csv")
def export_csv():
    key = request.args.get("key", "")
    if key != ADMIN_KEY:
        return "403 Forbidden", 403

    if not os.path.exists(LEADS_FILE):
        return "Chưa có dữ liệu khách hàng nào!", 404

    with open(LEADS_FILE, "r", encoding="utf-8-sig") as f:
        csv_data = f.read()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": "attachment; filename=danh_sach_khach_hang.csv"}
    )
# ==============================================================================
# 2 TRANG LANDING PAGE CHUẨN SEO CHO TOOL TIKTOK & TELEGRAM
# ==============================================================================
TOOL_LANDING_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ page_title }}</title>
    <meta name="description" content="{{ meta_desc }}">
    <meta name="keywords" content="{{ meta_keys }}">
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; line-height: 1.6; }
        .container { max-width: 760px; margin: 0 auto; }
        .nav { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; padding-bottom: 12px; border-bottom: 1px solid #1e293b; flex-wrap: wrap; gap: 10px; }
        .nav a { color: #38bdf8; text-decoration: none; font-weight: 600; font-size: 14px; margin-right: 14px; }
        .hero { background: linear-gradient(135deg, #1e293b, #0f172a); border: 1px solid #334155; border-radius: 16px; padding: 28px; margin-bottom: 20px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); }
        .tag { background: #2563eb; color: #fff; font-size: 12px; font-weight: 700; padding: 4px 12px; border-radius: 99px; display: inline-block; margin-bottom: 10px; }
        h1 { font-size: 26px; margin: 0 0 12px 0; color: #fff; }
        .features { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; margin: 20px 0; }
        .feat-item { background: #1e293b; border: 1px solid #334155; padding: 16px; border-radius: 10px; }
        .feat-item h3 { margin: 0 0 6px 0; font-size: 16px; color: #38bdf8; }
        .feat-item p { margin: 0; font-size: 13px; color: #cbd5e1; }
        .download-box { background: linear-gradient(135deg, #1e3a8a, #312e81); border: 1px solid #4f46e5; border-radius: 14px; padding: 24px; margin-top: 20px; }
        .row { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 12px; }
        input[type="text"] { background: #0f172a; border: 1px solid #475569; color: #fff; padding: 12px 14px; border-radius: 8px; font-size: 15px; flex: 1; }
        .btn-green { background: #16a34a; color: #fff; border: none; padding: 12px 22px; border-radius: 8px; font-weight: 700; cursor: pointer; font-size: 15px; text-decoration: none; display: inline-block; }
        .btn-green:hover { background: #15803d; }
        .contact-bar { margin-top: 18px; padding-top: 14px; border-top: 1px dashed rgba(255,255,255,0.25); font-size: 13px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
    </style>
</head>
<body>
<div class="container">
    <div class="nav">
        <div>
            <a href="/">⚡ Tạo Mail OTP Miễn Phí</a>
            <a href="/tool-tiktok">🎵 Tool Auto TikTok</a>
            <a href="/tool-telegram">✈️ Tool Auto Telegram</a>
        </div>
    </div>

    <div class="hero">
        <span class="tag">{{ badge_text }}</span>
        <h1>{{ h1_title }}</h1>
        <p style="color: #94a3b8; font-size: 15px;">{{ intro_text }}</p>

        <div class="features">
            {% for f in features %}
            <div class="feat-item">
                <h3>{{ f.title }}</h3>
                <p>{{ f.desc }}</p>
            </div>
            {% endfor %}
        </div>

        <div class="download-box">
            <h2 style="margin: 0 0 6px 0; font-size: 19px;">🎁 Tải Bản Dùng Thử Miễn Phí Ngay Hôm Nay</h2>
            <p style="margin: 0; font-size: 13px; color: #c7d2fe;">Nhập SĐT Zalo, @Telegram hoặc Email của bạn để mở khóa link tải trực tiếp và nhận hỗ trợ cài đặt 1-1.</p>

            {% if unlocked_link %}
                <div style="background: #16a34a; padding: 16px; border-radius: 10px; margin-top: 14px;">
                    <div style="font-weight: 700; margin-bottom: 10px;">✅ Đã mở khóa link tải thành công!</div>
                    <a href="{{ unlocked_link }}" target="_blank" style="background: #fff; color: #15803d; padding: 10px 20px; border-radius: 8px; text-decoration: none; font-weight: 800; display: inline-block;">
                        ⬇️ BẤM VÀO ĐÂY ĐỂ TẢI FILE CÀI ĐẶT
                    </a>
                </div>
            {% else %}
                <form method="POST">
                    <div class="row">
                        <input type="text" name="contact" placeholder="Nhập SĐT Zalo, @Telegram hoặc Email..." required>
                        <button type="submit" class="btn-green">🔓 Mở Khóa Link Tải</button>
                    </div>
                </form>
            {% endif %}

            <div class="contact-bar">
                <span>💬 Hỗ trợ & Kích hoạt bản quyền 24/7:</span>
                <div>
                    <a href="https://t.me/linhhcc" target="_blank" style="background: #0284c7; color: #fff; padding: 6px 12px; border-radius: 6px; text-decoration: none; font-weight: 700; margin-right: 6px;">✈️ Telegram: @linhhcc</a>
                    <a href="https://zalo.me/0787789195" target="_blank" style="background: #2563eb; color: #fff; padding: 6px 12px; border-radius: 6px; text-decoration: none; font-weight: 700;">📞 Zalo: 0787789195</a>
                </div>
            </div>
        </div>
    </div>
</div>
</body>
</html>
"""

def xu_ly_luu_lead(contact, source_tool):
    if not contact:
        return
    file_exists = os.path.exists(LEADS_FILE)
    with open(LEADS_FILE, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Thời Gian", "Thông Tin Liên Hệ (Zalo/Tele/Mail)", "Nhu Cầu Quan Tâm", "IP Khách"])
        writer.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), contact, source_tool, request.remote_addr])

@app.route("/tool-tiktok", methods=["GET", "POST"])
def landing_tiktok():
    unlocked = None
    if request.method == "POST":
        contact = request.form.get("contact", "").strip()
        xu_ly_luu_lead(contact, "Tải Tool TikTok Pro")
        unlocked = os.environ.get("DOWNLOAD_URL_1", "#")

    features = [
        {"title": "🛡️ Chống Gắn Cờ Trình Duyệt", "desc": "Tích hợp lõi Chromium độc lập, quản lý hàng trăm Profile sạch kèm Proxy riêng từng nick."},
        {"title": "🤖 Tự Động Hóa Toàn Diện", "desc": "Tự động nuôi nick, tương tác, lướt video, đăng bài hàng loạt theo kịch bản chuẩn người thật."},
        {"title": "⚡ Tích Hợp Mail OTP Siêu Tốc", "desc": "Kết nối trực tiếp hệ thống đọc mã OTP tự động giúp đăng nhập và quản lý tài khoản nhàn tênh."}
    ]
    return render_template_string(
        TOOL_LANDING_HTML,
        page_title="Tải Phần Mềm Nuôi Nick & Auto TikTok Marketing Pro Miễn Phí",
        meta_desc="Download tool nuôi nick TikTok hàng loạt, tự động tương tác, quản lý đa tài khoản kèm Proxy chống gắn cờ. Tải bản dùng thử miễn phí ngay.",
        meta_keys="tool auto tiktok, phan mem nuoi nick tiktok, tool reg nick tiktok, tai tool tiktok marketing pro",
        badge_text="PHIÊN BẢN MỚI NHẤT 2027",
        h1_title="Phần Mềm Nuôi Nick & Tự Động Hóa TikTok Marketing Pro",
        intro_text="Giải pháp quản lý hàng trăm tài khoản TikTok trên một giao diện duy nhất. Tích hợp sẵn trình duyệt chống phát hiện, gắn Proxy độc lập và tự động hóa mọi thao tác.",
        features=features,
        unlocked_link=unlocked
    )

@app.route("/tool-telegram", methods=["GET", "POST"])
def landing_telegram():
    unlocked = None
    if request.method == "POST":
        contact = request.form.get("contact", "").strip()
        xu_ly_luu_lead(contact, "Tải Tool Telegram Pro")
        unlocked = os.environ.get("DOWNLOAD_URL_2", "#")

    features = [
        {"title": "🚀 Kéo Thành Viên & Seeding Tự Động", "desc": "Hỗ trợ quét thành viên nhóm mục tiêu, tự động gửi tin nhắn và tăng tương tác kênh nhanh chóng."},
        {"title": "🔐 Quản Lý Đa Tài Khoản An Toàn", "desc": "Hỗ trợ đăng nhập qua Session/Tdata kèm Proxy riêng biệt giúp hạn chế tối đa tình trạng khóa nick."},
        {"title": "📊 Báo Cáo & Xuất Dữ Liệu Thông Minh", "desc": "Theo dõi tiến độ chạy theo thời gian thực, tự động lọc và xuất danh sách khách hàng tiềm năng."}
    ]
    return render_template_string(
        TOOL_LANDING_HTML,
        page_title="Tải Phần Mềm Auto Telegram Marketing & Kéo Mem Miễn Phí",
        meta_desc="Download tool Telegram Marketing tự động kéo mem, gửi tin nhắn hàng loạt, nuôi nick Telegram an toàn. Nhận bản dùng thử miễn phí.",
        meta_keys="tool telegram marketing, phan mem keo mem telegram, tool auto telegram, tai tool telegram pro",
        badge_text="CÔNG CỤ MARKETING TỰ ĐỘNG",
        h1_title="Phần Mềm Auto Telegram Marketing & Quản Lý Đa Tài Khoản",
        intro_text="Tự động hóa quy trình tìm kiếm khách hàng, chăm sóc nhóm và quản lý số lượng lớn tài khoản Telegram ổn định, tiết kiệm tối đa thời gian vận hành.",
        features=features,
        unlocked_link=unlocked
    )
import bot_ban_key
threading.Thread(target=bot_ban_key.chay_bot_ban_key, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
