import json
import os
import threading
import time
from urllib.parse import quote
import urllib.request

# ==============================================================================
# CẤU HÌNH BOT BÁN KEY SIÊU NHẸ (Lấy từ Environment Variables trên Render)
# ==============================================================================
BOT_TOKEN = os.environ.get("KEY_BOT_TOKEN", "9169580095:AAF3c2SXci3yLA7q5OTnNljf84j8hH2xkZw")
ADMIN_ID = str(os.environ.get("KEY_ADMIN_ID", "https://t.me/linhhcc"))

# Thông tin ngân hàng nhận tiền (Dùng để tạo mã VietQR tự động điền số tiền)
BANK_ID = os.environ.get("BANK_ID", "STB")  # VD: MB, VCB, TCB, ACB, BIDV, VPB...
BANK_ACC = os.environ.get("BANK_ACC", "071020259999")
BANK_NAME = os.environ.get("BANK_NAME", "T T T T")

# Danh sách gói Key đang bán (Ní có thể sửa tên và giá tùy ý)
GOI_SAN_PHAM = {
    "tiktok_thang": {
        "ten": "🎵 Key Tool Auto TikTok Pro (1 Tháng)",
        "gia": 199000,
        "ma_kho": "tiktok",
    },
    "tiktok_vinhvien": {
        "ten": "🔥 Key Tool Auto TikTok Pro (Vĩnh Viễn)",
        "gia": 499000,
        "ma_kho": "tiktok",
    },
    "tele_thang": {
        "ten": "✈️ Key Tool Auto Telegram Pro (1 Tháng)",
        "gia": 199000,
        "ma_kho": "tele",
    },
    "combo_all": {
        "ten": "👑 Combo Full Tool TikTok + Tele + Tiện Ích",
        "gia": 349000,
        "ma_kho": "combo",
    },
}

KHO_KEY_FILE = "kho_key_tu_dong.json"
KHO_LOCK = threading.Lock()


def doc_kho_key():
    if not os.path.exists(KHO_KEY_FILE):
        return {
            "tiktok": ["DEMO-TIKTOK-KEY-001"],
            "tele": ["DEMO-TELE-KEY-001"],
            "combo": ["DEMO-COMBO-KEY-001"],
        }
    with open(KHO_KEY_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def luu_kho_key(data):
    with open(KHO_KEY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def goi_api_tg(method, payload):
    if "DÁN_TOKEN" in BOT_TOKEN or not BOT_TOKEN:
        return None
    url = f"https://telegram.org{BOT_TOKEN}/{method}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"[KeyBot] Lỗi API {method}: {e}")
        return None


def gui_menu_chinh(chat_id, ten_khach="bạn"):
    text = (
        f"👋 Xin chào <b>{ten_khach}</b>!\n\n"
        f"🚀 Chào mừng đến với <b>Hệ Thống Cấp Key Auto Tool 24/7</b>.\n"
        f"🌐 Web tạo Email OTP miễn phí: https://okev79.com"
        f"👇 <b>Chọn gói bản quyền bạn muốn kích hoạt bên dưới:</b>"
    )
    buttons = [
        [
            {
                "text": f"{v['ten']} - {v['gia']:,}đ",
                "callback_data": f"mua_{k}",
            }
        ]
        for k, v in GOI_SAN_PHAM.items()
    ]
    buttons.append([
        {"text": "📦 Kiểm Tra Kho Key", "callback_data": "xem_kho"},
        {"text": "💬 Hỗ Trợ Admin", "url": "https://t.me"},
    ])
    goi_api_tg(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": buttons},
        },
    )


def xu_ly_tin_nhan(msg):
    chat_id = str(msg["chat"]["id"])
    text = msg.get("text", "").strip()
    ten_khach = msg["from"].get("first_name", "Khách")

    if text.startswith("/start"):
        gui_menu_chinh(chat_id, ten_khach)

    # Lệnh dành riêng cho Admin nạp thêm Key: /napkey tiktok KEY-ABC-123
    elif text.startswith("/napkey") and chat_id == ADMIN_ID:
        parts = text.split(maxsplit=2)
        if len(parts) < 3 or parts[1] not in ["tiktok", "tele", "combo"]:
            goi_api_tg(
                "sendMessage",
                {
                    "chat_id": chat_id,
                    "text": "❌ Cú pháp chuẩn:\n<code>/napkey tiktok KEY_MOI</code>\n(Mã kho gồm: <code>tiktok</code>, <code>tele</code>, <code>combo</code>)",
                    "parse_mode": "HTML",
                },
            )
            return
        ma_kho, key_moi = parts[1], parts[2].strip()
        with KHO_LOCK:
            kho = doc_kho_key()
            kho.setdefault(ma_kho, []).append(key_moi)
            luu_kho_key(kho)
        goi_api_tg(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": f"✅ Đã nạp Key <code>{key_moi}</code> vào kho <b>{ma_kho}</b>! (Hiện có: {len(kho[ma_kho])} key)",
                "parse_mode": "HTML",
            },
        )


def xu_ly_nut_bam(cb):
    cb_id = cb["id"]
    chat_id = str(cb["message"]["chat"]["id"])
    user_id = str(cb["from"]["id"])
    username = cb["from"].get("username", "Không có")
    data = cb.get("data", "")

    goi_api_tg("answerCallbackQuery", {"callback_query_id": cb_id})

    if data == "xem_kho":
        kho = doc_kho_key()
        msg = (
            "📦 <b>TÌNH TRẠNG KHO KEY HIỆN TẠI:</b>\n"
            f"• Tool TikTok Pro: <b>{len(kho.get('tiktok', []))}</b> key sẵn sàng\n"
            f"• Tool Telegram Pro: <b>{len(kho.get('tele', []))}</b> key sẵn sàng\n"
            f"• Combo Full Tool: <b>{len(kho.get('combo', []))}</b> key sẵn sàng"
        )
        goi_api_tg(
            "sendMessage",
            {"chat_id": chat_id, "text": msg, "parse_mode": "HTML"},
        )

    elif data.startswith("mua_"):
        ma_goi = data.replace("mua_", "")
        sp = GOI_SAN_PHAM.get(ma_goi)
        if not sp:
            return
        noi_dung_ck = f"MUAKEY {user_id[-5:]}"
        qr_url = (
            f"https://vietqr.io{BANK_ID}-{BANK_ACC}-compact2.png"
            f"?amount={sp['gia']}&addInfo={quote(noi_dung_ck)}&accountName={quote(BANK_NAME)}"
        )
        caption = (
            f"🛒 <b>ĐƠN HÀNG: {sp['ten']}</b>\n"
            f"💰 Số tiền: <b>{sp['gia']:,} VNĐ</b>\n"
            f"🏦 Ngân hàng: <b>{BANK_ID}</b> - STK: <code>{BANK_ACC}</code>\n"
            f"📝 Nội dung CK: <code>{noi_dung_ck}</code>\n\n"
            f"📲 Quét mã QR bên trên để thanh toán, sau đó bấm nút <b>Tôi Đã Chuyển Khoản</b> bên dưới!"
        )
        buttons = [
            [
                {
                    "text": "✅ Tôi Đã Chuyển Khoản",
                    "callback_data": f"dack_{ma_goi}",
                }
            ],
            [{"text": "🔙 Quay Lại Menu", "callback_data": "menu_chinh"}],
        ]
        goi_api_tg(
            "sendPhoto",
            {
                "chat_id": chat_id,
                "photo": qr_url,
                "caption": caption,
                "parse_mode": "HTML",
                "reply_markup": {"inline_keyboard": buttons},
            },
        )

    elif data == "menu_chinh":
        gui_menu_chinh(chat_id)

    elif data.startswith("dack_"):
        ma_goi = data.replace("dack_", "")
        sp = GOI_SAN_PHAM.get(ma_goi)
        if not sp:
            return
        goi_api_tg(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": "⏳ <b>Đã gửi yêu cầu xác nhận!</b> Hệ thống đang kiểm tra giao dịch và sẽ gửi Key cho bạn ngay trong giây lát...",
                "parse_mode": "HTML",
            },
        )

        # Báo ngay về Telegram của Admin kèm nút Duyệt 1 chạm
        if ADMIN_ID and "DÁN_ID" not in ADMIN_ID:
            msg_admin = (
                f"💰 <b>CÓ KHÁCH BÁO CHUYỂN KHOẢN MUA KEY!</b>\n"
                f"👤 Khách: @{username} (ID: <code>{user_id}</code>)\n"
                f"📦 Gói mua: <b>{sp['ten']}</b>\n"
                f"💵 Số tiền: <b>{sp['gia']:,}đ</b>"
            )
            admin_btns = [[
                {
                    "text": "✅ Duyệt & Tự Động Giao Key",
                    "callback_data": f"duyet_{user_id}_{sp['ma_kho']}",
                },
                {
                    "text": "❌ Từ Chối",
                    "callback_data": f"tuchoi_{user_id}",
                },
            ]]
            goi_api_tg(
                "sendMessage",
                {
                    "chat_id": ADMIN_ID,
                    "text": msg_admin,
                    "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": admin_btns},
                },
            )

    elif data.startswith("duyet_") and chat_id == ADMIN_ID:
        _, khach_id, ma_kho = data.split("_")
        with KHO_LOCK:
            kho = doc_kho_key()
            ds_key = kho.get(ma_kho, [])
            if not ds_key:
                goi_api_tg(
                    "sendMessage",
                    {
                        "chat_id": ADMIN_ID,
                        "text": f"⚠️ Kho <b>{ma_kho}</b> đã hết Key! Hãy nạp thêm bằng lệnh <code>/napkey {ma_kho} KEY_MOI</code> rồi bấm duyệt lại.",
                        "parse_mode": "HTML",
                    },
                )
                return
            key_giao = ds_key.pop(0)
            luu_kho_key(kho)

        goi_api_tg(
            "sendMessage",
            {
                "chat_id": khach_id,
                "text": (
                    f"🎉 <b>THANH TOÁN THÀNH CÔNG!</b>\n\n"
                    f"🔑 Mã Key kích hoạt của bạn là:\n<code>{key_giao}</code>\n\n"
                    f"📥 Tải phần mềm tại: https://okev79.com"
                    f"💬 Cần hỗ trợ cài đặt nhắn ngay: @linhhcc"
                ),
                "parse_mode": "HTML",
            },
        )
        goi_api_tg(
            "sendMessage",
            {
                "chat_id": ADMIN_ID,
                "text": f"✅ Đã giao thành công Key <code>{key_giao}</code> cho khách ID <code>{khach_id}</code>!",
                "parse_mode": "HTML",
            },
        )

    elif data.startswith("tuchoi_") and chat_id == ADMIN_ID:
        khach_id = data.split("_")[1]
        goi_api_tg(
            "sendMessage",
            {
                "chat_id": khach_id,
                "text": "❌ Hệ thống chưa nhận được thanh toán cho đơn hàng này. Nếu có nhầm lẫn, vui lòng nhắn trực tiếp @linhhcc để được kiểm tra ngay!",
            },
        )


def chay_bot_ban_key():
    if "DÁN_TOKEN" in BOT_TOKEN or not BOT_TOKEN:
        print("[KeyBot] Chưa cấu hình KEY_BOT_TOKEN trên Render.")
        return
    print("[KeyBot] 🚀 Bot bán Key tự động đã khởi động!")
    offset = 0
    while True:
        try:
            res = goi_api_tg(
                "getUpdates", {"offset": offset, "timeout": 25}
            )
            if res and res.get("ok"):
                for item in res.get("result", []):
                    offset = item["update_id"] + 1
                    if "message" in item:
                        xu_ly_tin_nhan(item["message"])
                    elif "callback_query" in item:
                        xu_ly_nut_bam(item["callback_query"])
        except Exception as e:
            print(f"[KeyBot] Lỗi vòng lặp: {e}")
        time.sleep(3)


if __name__ == "__main__":
    chay_bot_ban_key()
