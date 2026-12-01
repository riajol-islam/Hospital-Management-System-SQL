 @app.get("/api/debug-auth")
def debug_auth():
    conn = get_db()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id, username, is_active, password_hash FROM users WHERE username = 'admin'")
            row = cursor.fetchone()
            if not row:
                return {"found": False}
            stored = row.get("password_hash") or ""
            return {
                "found": True,
                "username": row.get("username"),
                "is_active": row.get("is_active"),
                "hash_prefix": stored[:10],
                "hash_len": len(stored),
                "verify_Admin1234": verify_password("Admin@1234", stored),
            }
    finally:
        conn.close()
