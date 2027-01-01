import os
import psycopg2
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash, check_password_hash

DATABASE_URL = os.environ.get("DATABASE_URL", "")

def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("Chưa cấu hình DATABASE_URL trên Render!")
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def init_db():
    if not DATABASE_URL:
        print("[HHCC-DB] Bỏ qua init_db vì chưa có DATABASE_URL.")
        return
    conn = get_conn()
    cur = conn.cursor()
    # Bảng tài khoản & ví tiền khách hàng
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username VARCHAR(64) UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            balance BIGINT DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    # Bảng lịch sử đơn hàng (Tool, Tài nguyên, Buff SMM, Proxy)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id SERIAL PRIMARY KEY,
            user_id INT REFERENCES users(id),
            category VARCHAR(32),
            item_name TEXT,
            quantity INT DEFAULT 1,
            total_price BIGINT,
            result_data TEXT,
            status VARCHAR(32) DEFAULT 'Hoàn thành',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    # Bảng sản phẩm Tool & Ứng dụng siêu nhẹ của riêng bạn
    cur.execute("""
        CREATE TABLE IF NOT EXISTS local_products (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            price BIGINT NOT NULL,
            stock_keys TEXT DEFAULT '',
            download_url TEXT DEFAULT ''
        );
    """)
    # Bảng Video YouTube chia sẻ trên web
    cur.execute("""
        CREATE TABLE IF NOT EXISTS youtube_videos (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            youtube_id VARCHAR(32) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    # Bảng chống cộng trùng giao dịch SePay
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sepay_logs (
            tx_id VARCHAR(64) PRIMARY KEY,
            user_id INT,
            amount BIGINT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    cur.close()
    conn.close()
    print("[HHCC-DB] ✅ Đã khởi tạo thành công cấu trúc Neon PostgreSQL!")

def dang_ky_user(username, password):
    username = username.strip().lower()
    if len(username) < 4 or len(password) < 4:
        return False, "Tên đăng nhập và mật khẩu phải từ 4 ký tự trở lên!"
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id;",
            (username, generate_password_hash(password))
        )
        conn.commit()
        return True, "Đăng ký thành công!"
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return False, "Tên đăng nhập đã tồn tại!"
    finally:
        cur.close()
        conn.close()

def dang_nhap_user(username, password):
    username = username.strip().lower()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = %s;", (username,))
    user = cur.fetchone()
    cur.close()
    conn.close()
    if user and check_password_hash(user["password_hash"], password):
        return dict(user)
    return None

def lay_user_theo_id(user_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, username, balance FROM users WHERE id = %s;", (user_id,))
    u = cur.fetchone()
    cur.close()
    conn.close()
    return dict(u) if u else None

def cap_nhat_so_du(user_id, so_tien_thay_doi):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET balance = balance + %s WHERE id = %s AND balance + %s >= 0 RETURNING balance;",
        (so_tien_thay_doi, user_id, so_tien_thay_doi)
    )
    row = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return row["balance"] if row else None
