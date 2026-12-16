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
    """同一個 Google 或同一個信箱回到同一筆會員，並保留已綁的 LINE。"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE member
                SET email = %s,
                    email_verified = %s,
                    name = COALESCE(name, %s),
                    picture = COALESCE(picture, %s),
                    updated_at = now()
                WHERE google_sub = %s
                RETURNING {_PROFILE_RETURNING}
                """,
                (email, email_verified, name, picture, google_sub),
            )
            row = cur.fetchone()
            if row is None:
                cur.execute(
                    f"""
                    UPDATE member
                    SET google_sub = %s,
                        email = %s,
                        email_verified = %s,
                        name = COALESCE(name, %s),
                        picture = COALESCE(picture, %s),
                        updated_at = now()
                    WHERE google_sub IS NULL
                      AND email IS NOT NULL
                      AND lower(email) = lower(%s)
                    RETURNING {_PROFILE_RETURNING}
                    """,
                    (google_sub, email, email_verified, name, picture, email),
                )
                row = cur.fetchone()
            if row is None:
                cur.execute(
                    f"""
                    INSERT INTO member (google_sub, email, name, picture, email_verified)
                    VALUES (%s, %s, %s, %s, %s)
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
    """同一個 LINE，或信箱對到已有的 Gmail 會員，就寫進那一筆，不另開帳號。"""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE member
                SET email = COALESCE(email, %s),
                    name = COALESCE(name, %s),
                    picture = COALESCE(picture, %s),
                    email_verified = true,
                    updated_at = now()
                WHERE line_user_id = %s
                RETURNING {_PROFILE_RETURNING}
                """,
                (email, name, picture, line_user_id),
            )
            row = cur.fetchone()
            if row is None and email:
                cur.execute(
                    f"""
                    UPDATE member
                    SET line_user_id = %s,
                        email = COALESCE(email, %s),
                        name = COALESCE(name, %s),
                        picture = COALESCE(picture, %s),
                        email_verified = true,
                        updated_at = now()
                    WHERE line_user_id IS NULL
                      AND email IS NOT NULL
                      AND lower(email) = lower(%s)
                    RETURNING {_PROFILE_RETURNING}
                    """,
                    (line_user_id, email, name, picture, email),
                )
                row = cur.fetchone()
            if row is None:
                cur.execute(
                    f"""
                    INSERT INTO member (line_user_id, email, name, picture, email_verified)
                    VALUES (%s, %s, %s, %s, true)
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
