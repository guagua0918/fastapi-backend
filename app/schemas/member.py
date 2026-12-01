from pydantic import BaseModel, Field


class MemberProfile(BaseModel):
    id: int
    email: str | None = None
    name: str | None = Field(default=None, description="Google／LINE 顯示名，設定頁不改")
    display_name: str | None = Field(default=None, description="使用者自訂顯示名稱")
    picture: str | None = None
    line_user_id: str | None = None
    google_sub: str | None = None


class MemberProfileUpdate(BaseModel):
    display_name: str = Field(min_length=2, max_length=40)


class LineLiffLogin(BaseModel):
    id_token: str = Field(min_length=20, description="liff.getIDToken()")
