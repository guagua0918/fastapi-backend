from app.core.db import get_connection


def _to_profile(row) -> dict:
    return {
        "id": row[0],
        "email": row[1],
        "name": row[2],
        "display_name": row[3],
        "picture": row[4],
        "line_user_id": row[5] if len(row) > 5 else None,
        "google_sub": row[6] if len(row) > 6 else None,
    }


_PROFILE_RETURNING = "id, email, name, display_name, picture, line_user_id, google_sub"


def upsert_google_member(
    google_sub: str,
    email: str,
    name: str | None,
    picture: str | None,
    email_verified: bool,
) -> dict:
    """只更新 Google 欄位；不碰 display_name、line_user_id。"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO member (google_sub, email, name, picture, email_verified)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (google_sub) DO UPDATE
                SET email = EXCLUDED.email,
                    name = EXCLUDED.name,
                    picture = EXCLUDED.picture,
                    email_verified = EXCLUDED.email_verified,
                    updated_at = now()
                RETURNING {_PROFILE_RETURNING}
                """,
                (google_sub, email, name, picture, email_verified),
            )
            row = cur.fetchone()
        conn.commit()
    return _to_profile(row)


def upsert_line_member(
    line_user_id: str,
    email: str | None,
    name: str | None,
    picture: str | None,
) -> dict:
    """LIFF 驗完 ID Token 後寫入／更新；不覆蓋已綁的 google_sub。"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO member (line_user_id, email, name, picture, email_verified)
                VALUES (%s, %s, %s, %s, true)
                ON CONFLICT (line_user_id) DO UPDATE
                SET email = COALESCE(EXCLUDED.email, member.email),
                    name = COALESCE(EXCLUDED.name, member.name),
                    picture = COALESCE(EXCLUDED.picture, member.picture),
                    email_verified = true,
                    updated_at = now()
                RETURNING {_PROFILE_RETURNING}
                """,
                (line_user_id, email, name, picture),
            )
            row = cur.fetchone()
        conn.commit()
    return _to_profile(row)


def update_display_name(member_id: int, display_name: str) -> dict | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE member
                SET display_name = %s, updated_at = now()
                WHERE id = %s AND email_verified = true
                RETURNING {_PROFILE_RETURNING}
                """,
                (display_name, member_id),
            )
            row = cur.fetchone()
        conn.commit()
    if row is None:
        return None
    return _to_profile(row)


def get_verified_member(member_id: int) -> dict | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_PROFILE_RETURNING}
                FROM member
                WHERE id = %s AND email_verified = true
                """,
                (member_id,),
            )
            row = cur.fetchone()
    if row is None:
        return None
    return _to_profile(row)
