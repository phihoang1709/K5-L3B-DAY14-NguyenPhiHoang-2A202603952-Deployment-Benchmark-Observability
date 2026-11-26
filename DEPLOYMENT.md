# Deployment Information

> **Agent:** Part 6 — Production-ready AI Agent (`06-lab-complete/`, PASS 12/12)
> **Platform:** Railway (builder DOCKERFILE theo `railway.toml`, healthcheckPath `/health`)

## Public URL

```
https://agent-production-da87c768.up.railway.app
```

## Platform

Railway — project `day14-agent`
https://railway.com/project/78c72505-8743-47a9-970a-d0ba12d22535

| Service | Trạng thái |
|---|---|
| `agent` (build từ Dockerfile của `06-lab-complete/`) | ● Online |
| `Redis` (Redis trên Railway) | ● Online |

## Các bước deploy đã làm

```bash
cd 06-lab-complete
railway init --name day14-agent            # tạo project
railway add --database redis               # tạo Redis trên Railway
railway add --service agent                # tạo service agent
railway service agent                      # link service

# Biến môi trường đặt trên nền tảng (KHÔNG ghi trong code)
railway variables --service agent \
  --set 'AGENT_API_KEY=***' \
  --set 'REDIS_URL=redis://default:***@redis.railway.internal:6379' \
  --set 'ENVIRONMENT=production'

railway up                                 # build image từ Dockerfile, deploy
railway domain                             # cấp public URL
```

## Environment Variables Set (trên nền tảng)

- `AGENT_API_KEY` — key client gửi qua header `X-API-Key`
- `REDIS_URL` — trỏ tới Redis của Railway (bắt buộc để `/ready` trả 200)
- `ENVIRONMENT=production`
- `PORT` — Railway tự cấp (Dockerfile CMD đọc `${PORT:-8000}`)
- `RATE_LIMIT_PER_MINUTE`, `DAILY_BUDGET_USD`, `MONTHLY_BUDGET_USD` — dùng giá trị mặc định trong code

## Test Commands — kết quả thật (26/11/2026)

```bash
BASE="https://agent-production-da87c768.up.railway.app"

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"
# → 200

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"
# → 200   (Redis trên Railway kết nối OK)

curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -d '{"question":"Hello"}'
# → 401   (thiếu API key)

curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'
# → 200   ($AGENT_API_KEY = giá trị biến AGENT_API_KEY đã đặt trên Railway)

# Body trả về khi có key:
# {"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","cost_usd":1.11e-05,"environment":"production"}
```

`python check_production_ready.py --skip-docker --public-url https://agent-production-da87c768.up.railway.app`
→ `Result: 10/12 tiêu chí đạt · 38/38 checks passed` (2 mục ⚠️ là phần Docker bị bỏ ở chế độ nhanh; bản chạy đầy đủ với Docker đã PASS 12/12).

## Screenshots

- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)

## Lưu ý

- `REDIS_URL` đặt bằng CLI có thể hiện password thẳng (Railway CLI expand reference) — nếu xoay password Redis cần set lại biến này. Khi xoay: đổi trên Railway dashboard rồi set lại `REDIS_URL`.
- Sau khi xong lab và được chấm, tắt service trên Railway để không phát sinh chi phí (RULES.md).
