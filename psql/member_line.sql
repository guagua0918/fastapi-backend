-- LINE／Google 雙登入：line_user_id；google_sub／email 改為可空（純 LINE 用戶）
-- 在既有庫執行一次即可

ALTER TABLE member
  ALTER COLUMN google_sub DROP NOT NULL;

ALTER TABLE member
  ALTER COLUMN email DROP NOT NULL;

ALTER TABLE member
  ADD COLUMN IF NOT EXISTS line_user_id text;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'member_line_user_id_key'
  ) THEN
    ALTER TABLE member ADD CONSTRAINT member_line_user_id_key UNIQUE (line_user_id);
  END IF;
END $$;
