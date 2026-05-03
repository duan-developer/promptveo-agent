# PromptVeo - Tối ưu Prompt cho Video AI

PromptVeo là ứng dụng web chuyên biệt giúp người dùng **tối ưu prompt** cho video AI bằng Google Gemini. Nền tảng cung cấp thêm tính năng **tạo video AI từ văn bản** (Text-to-Video) để người dùng có thể tạo video ngay sau khi có prompt hoàn hảo.

## Chức năng chính

### 1. Tối ưu Prompt (Chức năng chính)
- AI phân tích và bổ sung chi tiết kỹ thuật cho prompt
- Tự động thêm: góc quay, ánh sáng, chuyển động camera, phong cách hình ảnh
- Cấu trúc prompt được tối ưu cho Veo3
- Template prompt đa dạng cho nhiều phong cách video

### 2. Tạo Video AI (Tính năng bổ sung)
- Text-to-Video: Tạo video từ prompt đã tối ưu
- Tích hợp Leonardo AI (Seedance)
- Người dùng có thể copy prompt để dùng ở công cụ khác hoặc tạo video ngay trên PromptVeo

### 3. Quản lý & Xác thực
- Đăng ký, đăng nhập và xác thực bằng JWT
- Lưu trữ lịch sử prompt và video
- Dashboard người dùng
- Dashboard quản trị admin
- Khóa / mở khóa tài khoản người dùng

## Stack chính

- Flask, Flask-SQLAlchemy, Flask-Migrate
- Flask-JWT-Extended, Marshmallow
- PostgreSQL (**only**)
- Google Gemini API
- Leonardo AI API (Seedance)

## Lưu ý quan trọng

- CSDL chỉ hỗ trợ PostgreSQL.
- Video duration bị khóa **6s** (cost control).
- Resolution mode bị khóa **720p**.
- Aspect ratio hỗ trợ: `16:9`, `9:16`, `1:1`, `4:3`.
- Audio có thể bị backend tự tắt để giữ chi phí thấp.

## Cài đặt nhanh

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Sau đó sửa `.env`:

```env
FLASK_ENV=development
SECRET_KEY=change-me-in-production
JWT_SECRET_KEY=change-me-in-production

DATABASE_URL=postgresql://postgres:password@localhost:5432/ai_web

GEMINI_API_KEY=your_gemini_api_key_here
LEONARDO_API_KEY=your_leonardo_api_key_here
```

## Chạy ứng dụng

```bash
python run.py
```

Mặc định chạy tại: `http://0.0.0.0:5000`

## Flask CLI commands

```bash
flask init-db
flask drop-db
flask create-admin
flask seed-db
```

## API chính

### Auth
- `POST /api/auth/signup`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `POST /api/auth/refresh`

### Prompt
- `POST /api/prompts/optimize`
- `GET /api/prompts`
- `POST /api/prompts`
- `GET /api/prompts/<id>`
- `PUT /api/prompts/<id>`
- `DELETE /api/prompts/<id>`

### Video
- `POST /api/videos/generate`
- `GET /api/videos/generate/<id>/status`
- `GET /api/videos`
- `GET /api/videos/<id>`
- `DELETE /api/videos/<id>`
- `POST /api/videos/<id>/retry`

Ví dụ generate video:

```json
{
  "prompt": "Cinematic shot of sunset over ocean",
  "aspect_ratio": "16:9",
  "duration": "6s",
  "resolution": "720p",
  "generate_audio": true
}
```

## Cấu trúc thư mục

```text
app/
  routes/        # main, auth, api, videos, admin
  services/      # gemini_service, leonardo_video_service
  templates/     # giao diện HTML
  static/        # css/js
config.py
run.py
requirements.txt
.env.example
```

## Troubleshooting nhanh

- Lỗi DB: kiểm tra `DATABASE_URL` có bắt đầu bằng `postgresql://`.
- Lỗi Gemini: kiểm tra `GEMINI_API_KEY`.
- Lỗi Leonardo: kiểm tra `LEONARDO_API_KEY`.
- Nếu thay env, restart app.

