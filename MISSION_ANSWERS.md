# Day 14 Lab - Mission Answers

> **Họ tên:** Nguyễn Phi Hoàng · **MSSV:** 2A202603952 · **Lớp:** L3B
> **Repo:** `K5-L3B-DAY14-NguyenPhiHoang-2A202603952-Deployment-Benchmark-Observability`
>
> Ghi chú môi trường: máy Windows 11, chạy Python trong **WSL2/Ubuntu + Docker Desktop** theo khuyến nghị của README. Docker Desktop qua WSL integration bị lỗi trên máy này (distro Ubuntu không nhận `docker` CLI), nên các lệnh Python/Linux chạy trong container Linux có mount repo + docker.sock, kết quả lệnh giữ nguyên như thật.

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns tìm được trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secret trong code** — `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@..."`. Push lên GitHub là lộ key/ngay lập tức, ai cũng đọc được DB password.
2. **Dùng `print()` thay cho logging có cấu trúc** — `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` còn in luôn secret ra log. Không có timestamp/level, không parse được bằng log aggregator.
3. **Không có health check endpoint** — platform (Railway/Render/K8s) không biết agent còn sống hay đã chết để restart.
4. **Bind `host="localhost"` + port cố định 8000** — trong container thì không ai gọi được vào (chỉ loopback), và Railway/Render cấp `PORT` qua env var nên port cứng sẽ không chạy được trên cloud.
5. **`reload=True` (debug reload) chạy trong production** — tốn tài nguyên, watch file liên tục, và có thể tự restart giữa request.
6. **Config cố định trong code** (`DEBUG = True`, `MAX_TOKENS = 500`) — không đổi được giữa dev/staging/prod mà không sửa code (vi phạm 12-Factor #3 Config).
7. **Không xử lý shutdown** — không bắt SIGTERM, bị kill đột ngột thì request đang chạy bị cắt giữa chừng.

### Exercise 1.2: Chạy basic version

```bash
$ cd 01-localhost-vs-production/develop
$ python app.py            # chạy ở port 8011 (port 8000 máy này bị chiếm)
$ curl -X POST "http://localhost:8011/ask?question=Hello"
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Nó chạy. Nhưng log server cho thấy vì sao không production-ready:

```text
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this   ← in secret ra log!
[DEBUG] Response: Đây là câu trả lời từ AI agent (mock)...
INFO:     127.0.0.1:39332 - "POST /ask?question=Hello HTTP/1.1" 200 OK
```

`curl http://localhost:8011/health` → **404** (không có health check).

### Exercise 1.3: So sánh develop vs production (`01-localhost-vs-production/production/`)

Bản production chạy kiểm chứng:

```bash
$ cd 01-localhost-vs-production/production && cp .env.example .env
$ PORT=8012 python app.py
$ curl -s http://localhost:8012/health
{"status":"ok","uptime_seconds":3.5,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:07:02.571199+00:00"}
$ curl -s http://localhost:8012/ready
{"ready":true}
$ curl -s -X POST http://localhost:8012/ask -H "Content-Type: application/json" -d '{"question": "What is Docker?"}'
{"question":"What is Docker?","answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!","model":"gpt-4o-mini"}
```

| Feature | Basic (develop) | Advanced (production) | Tại sao quan trọng? |
|---------|-------|----------|---------------------|
| Config | Hardcode key, DEBUG, port trong code | Đọc từ env vars qua `config.py` (`os.getenv`) | Cùng một image chạy được ở dev/staging/prod, không lộ secret khi commit; platform cấp `PORT` tự động |
| Health check | ❌ không có | ✅ `/health` (liveness) + `/ready` (readiness) | Platform biết khi nào cần **restart** container (/health fail) và khi nào **ngừng route traffic** (/ready fail) — hai hành động khác nhau |
| Logging | `print()` kể cả secret | JSON có cấu trúc (`json.dumps`), không log secret | Log JSON dễ parse/tìm kiếm trong Datadog/Loki; không lộ secret; gắn được request_id để trace |
| Shutdown | Đột ngột (không bắt SIGTERM) | Graceful qua `lifespan` + `signal` | Request đang chạy được hoàn thành trước khi thoát → không mất data, không cắt ngang người dùng |
| Bind | `host="localhost"` | `host="0.0.0.0"` + port từ `PORT` env | Container/cloud route traffic vào được; port do platform cấp |
| CORS | không có | `CORSMiddleware` với origins từ config | Browser client gọi được, giới hạn origin đúng |

### Checkpoint 1 — trả lời

- **Vì sao hardcode secret nguy hiểm?** Secret nằm trong git history — kể cả xoá file vẫn còn trong các commit cũ; ai có quyền đọc repo (hoặc repo bị public) là có key; không thu hồi/rotate được nhanh gọn.
- **Vì sao cần health check?** `/health` (liveness) báo process còn sống để platform restart khi chết; `/ready` (readiness) báo instance sẵn sàng nhận traffic để load balancer ngừng gửi request khi chưa sẵn sàng — không restart nhầm instance chỉ đang quá tải.
- **Graceful shutdown là gì?** Nhận SIGTERM → ngừng nhận request mới → chờ request in-flight hoàn thành → mới thoát. Không có nó, `docker stop`/deploy mới sẽ cắt ngang request người dùng đang gọi.

---

## Part 2: Docker

### Exercise 2.1: Đọc `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (full distribution, ~1 GB — OS + Python runtime + build tools).
2. **Working directory:** `/app`.
3. **COPY requirements.txt trước** để tận dụng Docker layer cache: chỉ khi `requirements.txt` đổi thì layer `pip install` mới phải chạy lại; mọi lần sửa code sau đó không phải cài lại dependencies (build nhanh hơn nhiều lần).
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, bị override hoàn toàn khi `docker run image <lệnh-khác>`; `ENTRYPOINT` là lệnh cố định, tham số trên CLI được nối vào thay vì thay thế. Production hay dùng cả hai: `ENTRYPOINT` cố định chương trình, `CMD` chứa tham số mặc định có thể override.

### Exercise 2.2: Build và run image develop

```bash
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .    # build từ gốc repo
$ docker run -d -p 8000:8000 my-agent:develop
$ curl -s -X POST "http://localhost:8000/ask?question=What%20is%20Docker?"
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

Size: xem bảng ở Exercise 2.3.

### Exercise 2.3: Multi-stage build (`02-docker/production/Dockerfile`)

- **Stage 1 (builder):** `python:3.11-slim` + `gcc`, `libpq-dev`, cài dependencies bằng `pip install --user` → kết quả nằm ở `/root/.local`. Stage này có compiler, không dùng để deploy.
- **Stage 2 (runtime):** chỉ `COPY --from=builder /root/.local` + source code, chạy bằng non-root user `appuser`, có `HEALTHCHECK`.
- **Vì sao nhỏ hơn:** runtime stage không mang theo pip cache, gcc/apt lists — những thứ chỉ cần lúc build. Chỉ copy kết quả cài đặt.

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)

Kiến trúc:

```
Client ──▶ Nginx :80 (reverse proxy + rate limit 10r/s + security headers)
              │  proxy_pass http://agent_backend (upstream agent:8000, round-robin)
              ▼
           Agent (FastAPI, 2 workers, không expose port ra ngoài)
              │ REDIS_URL=redis://redis:6379/0
              ▼
           Redis :6379 (cache + rate-limit state, healthcheck redis-cli ping)
              ▼
           Qdrant :6333 (vector DB cho RAG)
```

- 4 services: `nginx` (cổng 80/443, port duy nhất expose), `agent` (build từ Dockerfile, chỉ trong mạng nội bộ), `redis` (image redis:7-alpine, có healthcheck), `qdrant` (qdrant/qdrant:v1.9.0).
- Services nói chuyện với nhau qua mạng nội bộ `internal` (bridge) bằng tên service làm hostname: nginx gọi `agent:8000`, agent gọi `redis:6379` và `http://qdrant:6333`. `depends_on` + `condition: service_healthy` đảm bảo Redis/Qdrant sẵn sàng trước khi agent start.

Kết quả build và đo bằng `docker images` (số thật từ máy):

```text
$ docker images | grep my-agent
my-agent    advanced   240MB      ← multi-stage, python:3.11-slim + non-root
my-agent    develop    1.67GB     ← single-stage, python:3.11 full

$ docker run -d -p 8017:8000 my-agent:develop
$ curl -s -X POST "http://localhost:8017/ask?question=What%20is%20Docker?"
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

- **Chênh lệch size: (1670 − 240) / 1670 ≈ 85.6% nhỏ hơn** — multi-stage bỏ compiler + pip cache, chỉ copy kết quả cài đặt sang runtime stage.

Kết quả test qua Nginx (stack `docker compose -p k5-day14 up -d`, 4 services đều healthy):

```text
$ curl http://localhost:80/health
{"status":"ok","uptime_seconds":7.8,"version":"2.0.0","timestamp":"2026-11-26T08:20:09.252888"}
$ curl -X POST http://localhost:80/ask -H "Content-Type: application/json" -d '{"question":"Explain microservices"}'
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
$ docker compose -p k5-day14 ps
agent: Up (healthy) · nginx: Up · qdrant: Up (healthy) · redis: Up (healthy)
```

Cả hai request đi qua Nginx (cổng 80) → proxy vào agent trong mạng nội bộ → chạy đúng.

---

## Part 3: Cloud Deployment

### Exercise 3.1/3.2: Deploy agent Part 6

- **URL: https://agent-production-da87c768.up.railway.app** (Railway, project `day14-agent`)
- Screenshot: `screenshots/dashboard.png`, `screenshots/running.png`, `screenshots/test.png`
- Agent được deploy là thư mục `06-lab-complete/` (đã `PASS 12/12`), Redis tạo trên Railway, `REDIS_URL` + `AGENT_API_KEY` đặt bằng biến môi trường trên nền tảng.

Kết quả 4 lệnh tự kiểm CP6 (đều trả đúng mã HTTP):

```text
$ curl -o /dev/null -w '%{http_code}' "$BASE/health"   → 200
$ curl -o /dev/null -w '%{http_code}' "$BASE/ready"    → 200
$ curl -o /dev/null -w '%{http_code}' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'
                                                       → 401
$ curl -o /dev/null -w '%{http_code}' -X POST "$BASE/ask" ... -H "X-API-Key: $AGENT_API_KEY" ...
                                                       → 200
$ curl "$BASE/health"
{"status":"ok"}
```

`check_production_ready.py --skip-docker --public-url <URL>` → 38/38 checks passed (public URL OK).

### So sánh `railway.toml` và `render.yaml`

| | `railway.toml` (Railway) | `render.yaml` (Render Blueprint) |
|---|---|---|
| Định dạng | TOML | YAML |
| Khai báo build | `[build] builder = "DOCKERFILE"` — Railway tự build image từ Dockerfile | `type: web` + `runtime: docker` (hoặc `runtime: python` với buildCommand/startCommand) |
| Health check | `[deploy] healthcheckPath = "/health"` | `healthCheckPath: /health` |
| Secret | Không ghi trong file — set bằng `railway variables set` hoặc dashboard | Khai báo key trong `envVars` nhưng phải `generateValue: true` (Render tự sinh) hoặc `sync: false` (điền trên dashboard) — không được ghi giá trị thật |
| Redis | Tạo service Redis riêng trên dashboard rồi đặt `REDIS_URL` | Có thể khai báo luôn service `- type: redis` trong cùng file |
| Điểm khác bản chất | Railway chào giá theo usage, deploy bằng CLI (`railway up`) | Render Blueprint auto-sync infra theo file trong git; free tier có cold start |

Vì sao cả hai đều cấm ghi secret thật vào file: file nằm trong git, ai đọc repo cũng thấy; nền tảng nào cũng có cơ chế inject secret lúc runtime.

### Exercise 3.3: Pipeline CI/CD của `03-cloud-deployment/production-cloud-run/`

Khi push lên `main`, Google Cloud Build chạy `cloudbuild.yaml` qua 4 step nối tiếp bằng `waitFor`: **(1) test** — container `python:3.11-slim` cài requirements và chạy `pytest`; **(2) build** — build Docker image, tag theo `$COMMIT_SHA` + `latest`, dùng `--cache-from` để tận dụng layer cache; **(3) push** — đẩy image lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`); **(4) deploy** — `gcloud run deploy` triển khai lên Cloud Run region `asia-southeast1`, `--min-instances=1` tránh cold start, `--max-instances=10`, secret `OPENAI_API_KEY` lấy từ Secret Manager (không hardcode). `service.yaml` là bản khai báo IaC của service (Knative spec): autoscaling 1–10 instances, `containerConcurrency: 80`, tài nguyên CPU/mem, env + secret bằng `secretKeyRef`, và `livenessProbe /health` + `startupProbe /ready` — có thể cập nhật bằng `gcloud run services replace`.

---

## Part 4: API Security

### Exercise 4.1: API Key authentication (bản develop)

```bash
$ AGENT_API_KEY=secret-key-123 PORT=8013 python app.py

$ curl -si -X POST http://localhost:8013/ask -H "Content-Type: application/json" -d '{"question":"hello"}' | head -1
HTTP/1.1 401 Unauthorized          ← không có key

$ curl -si -X POST http://localhost:8013/ask -H "X-API-Key: wrong-key" ... | head -1
HTTP/1.1 403 Forbidden             ← sai key

$ curl -si -X POST http://localhost:8013/ask -H "X-API-Key: secret-key-123" ... | head -1
HTTP/1.1 200 OK                    ← đúng key
```

### Exercise 4.2: JWT authentication (bản production)

```bash
$ PORT=8014 python app.py
$ curl -s -X POST http://localhost:8014/auth/token -H "Content-Type: application/json" \
      -d '{"username":"student","password":"demo123"}'
{"access_token":"eyJhbGciOiJIUzI1NiIsInR5c...","token_type":"bearer","expires_in_minutes":60,...}

$ curl -si -X POST http://localhost:8014/ask -H "Content-Type: application/json" -d '{"question":"hi"}' | head -1
HTTP/1.1 401 Unauthorized          ← không có token
```

JWT khác API key ở chỗ: token chứa `sub`/`role`/`exp`, server **xác minh chữ ký** mà không cần tra DB hay lưu state; key API là chuỗi bí mật tĩnh phải lưu và so sánh từng request.

### Exercise 4.3: Rate limiting

```bash
$ TOKEN=<token ở trên>
$ for i in $(seq 1 20); do
    curl -s -o /dev/null -w "%{http_code} " -X POST http://localhost:8014/ask \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"question":"test"}'
  done
200 200 200 200 200 200 200 200 200 200 429 429 429 429 429 429 429 429 429 429
```

Request 11 trở đi bị chặn vì tài khoản `student` giới hạn **10 request/phút** (sliding window). Headers khi bị chặn:

```text
HTTP/1.1 429 Too Many Requests
x-ratelimit-remaining: 0
retry-after: 59
```

`Retry-After` bảo client biết phải chờ bao lâu thay vì spam tiếp.

### Exercise 4.4: Cost guard (`04-api-gateway/production/cost_guard.py`)

Cách làm: mỗi user có một `UsageRecord` (input/output tokens, số request) reset theo ngày UTC. **Trước khi gọi LLM**, `check_budget()` so tổng cost đã dùng với `daily_budget_usd` ($1/user) — vượt thì raise `HTTPException(402)`; đồng thời có global budget ($10/ngày) → 503. **Sau khi gọi LLM**, `record_usage()` cộng token × đơn giá (`$0.00015/1K input`, `$0.0006/1K output`) và warn khi dùng ≥ 80% budget. Ý nghĩa: rate limit bảo vệ **tốc độ** (chống spam/DDoS), cost guard bảo vệ **tiền** — một request rất đắt (model lớn, prompt dài) vẫn có thể nằm trong rate limit nhưng làm cháy bill, nên cần cả hai. Điểm yếu của bản mẫu: state nằm **in-memory** — restart là mất đếm, chạy nhiều instance thì mỗi instance đếm riêng. Bản Part 6 của mình sửa đúng điểm này: cost lưu trong Redis (`INCRBYFLOAT` theo key ngày/tháng) nên sống sót qua restart và dùng chung cho mọi worker.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health checks (`05-scaling-reliability/develop/app.py`)

```bash
$ PORT=8015 python app.py
$ curl -s http://localhost:8015/health
{"status":"ok","uptime_seconds":3.6,"version":"1.0.0","environment":"development","timestamp":"...","checks":{"memory":{"status":"ok","used_percent":7.0}}}
$ curl -s http://localhost:8015/ready
{"ready":true,"in_flight_requests":1}
```

- `/health` = **liveness** — "process còn sống không?"; fail → platform **restart container**. Trả 200 kể cả khi phụ thuộc chết (chỉ đo process).
- `/ready` = **readiness** — "instance nhận được traffic chưa?"; fail → load balancer **ngừng route**, không restart. Khi đang startup/shutdown hay mất Redis thì trả 503.

### Exercise 5.2: Graceful shutdown

```bash
$ PORT=8015 python app.py &        # server PID $SRV
$ curl -X POST "http://localhost:8015/ask?question=health" &   # request đang chạy
$ sleep 0.5 && kill -TERM $SRV

→ request trả về 200 OK (không bị cắt)
→ server log: INFO: 127.0.0.1:49234 - "POST /ask?question=health HTTP/1.1" 200 OK
```

Flow: SIGTERM → uvicorn ngừng nhận kết nối mới → chờ request in-flight hoàn thành (`timeout_graceful_shutdown=30`) → lifespan shutdown chạy cleanup → thoát. Không có nó thì `docker stop` phải SIGKILL sau 10s và request đang chạy trả lỗi connection.

### Exercise 5.3: Stateless design

Vấn đề khi scale stateful: session lưu trong RAM từng instance → instance 1 tạo session, request sau bị round-robin sang instance 2 → **không có session** → mất hội thoại. Giải pháp trong `05-scaling-reliability/production/app.py`: toàn bộ state (conversation history) lưu vào **Redis** (`save_session`/`load_session`, TTL 1 giờ, giới hạn 20 message), instance chỉ còn là stateless worker — bất kỳ instance nào cũng phục vụ được bất kỳ request nào.

### Exercise 5.4 + 5.5: Load balancing + test stateless

```bash
$ cd 05-scaling-reliability/production
$ touch .env.local                       # compose cần file này (repo không có sẵn)
$ docker compose -p k5-day14-scaling up -d --build --scale agent=3
$ python test_stateless.py               # cổng 8080 qua Nginx
```

Kết quả chạy:

```text
$ docker compose -p k5-day14-scaling ps
agent: Up (healthy) × 3 · nginx: Up · redis: Up (healthy)

$ python test_stateless.py     # cổng 8080 qua Nginx
Request 1: [instance-704fae]   Q: What is Docker?
Request 2: [instance-4b10a2]   Q: Why do we need containers?
Request 3: [instance-4d3079]   Q: What is Kubernetes?
Request 4: [instance-704fae]   Q: How does load balancing work?
Request 5: [instance-4b10a2]   Q: What is Redis used for?
Instances used: {'instance-4b10a2', 'instance-4d3079', 'instance-704fae'}
✅ All requests served despite different instances!
--- Conversation History ---
Total messages: 10        ← đủ 5 lượt user + 5 lượt assistant, không mất message
✅ Session history preserved across all instances via Redis!
```

Giải thích: 5 request trong cùng một session được phục vụ bởi nhiều instance khác nhau (trường `served_by` khác nhau qua round-robin) nhưng **history vẫn liền mạch** vì session nằm trong Redis chứ không trong RAM của instance nào. Khi một instance chết, các instance còn lại vẫn trả lời được vì không ai "sở hữu" state.

---

## Kết quả `check_production_ready.py` (Part 6)

```
🔎 Kiểm tra ...\06-lab-complete  (Docker 29.5.3)

✅ 1. Dockerfile (multi-stage, < 500 MB) — build 9s, image 56 MB, container chạy /health 200
✅ 2. docker-compose.yml (agent + redis) — services: agent, redis (REDIS_URL + depends_on)
✅ 3. .dockerignore
✅ 4. Health check endpoint (GET /health) — uvicorn --workers 2 → 200
✅ 5. Readiness endpoint (GET /ready) — 200; Redis mất kết nối → 503, /health vẫn 200
✅ 6. API Key authentication — thiếu/sai key → 401, đúng key → 200
✅ 7. Rate limiting — 429 sau 5 request thành công (RATE_LIMIT_PER_MINUTE=5); restart agent vẫn 429 (state trong Redis)
✅ 8. Cost guard — 402 khi vượt DAILY_BUDGET_USD
✅ 9. Config từ environment variables
✅ 10. Structured logging — 12 dòng JSON
✅ 11. Graceful shutdown — SIGTERM lúc đang có request → request 200, exit code 0; docker stop 0.8s, exit 0
✅ 12. Public URL ready — railway.toml (builder DOCKERFILE + healthcheckPath "/health")

  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 41/41 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
```

Lệnh chạy đầy đủ (có Docker): `python check_production_ready.py`. Chế độ nhanh khi làm: `--skip-docker` / `--static-only`; sau khi deploy thêm `--public-url <URL>`.

## AI log

Bài làm dùng AI (OpenCode) hỗ trợ theo đúng RULES.md — ghi lại từng lần dùng:

| # | Hỏi gì | Nhận gì | Tự sửa/tự kiểm tra thế nào |
|---|--------|---------|---------------------------|
| 1 | Hoàn thiện các TODO trong `06-lab-complete/app/` (health/ready, auth, rate limit Redis, cost guard, JSON log, graceful shutdown) theo hợp đồng 12 tiêu chí trong README | Code cho 6 module + Dockerfile multi-stage + compose + `.env.example` + `railway.toml` | Đọc lại từng tiêu chí trong bảng "Script chấm"; chạy `python check_production_ready.py` tới khi đủ tiêu chí; tự tay gọi curl kiểm 401/200/429/402 |
| 2 | Vì sao chạy checker trên Windows không bao giờ PASS 12/12 | Windows không gửi được SIGTERM nên tiêu chí graceful shutdown luôn ⚠️ | Chạy trong môi trường Linux (WSL2/container) theo README, xác nhận nhận được đủ runtime checks |
| 3 | Chạy và chụp kết quả Part 1–5, Part 7 (load test, eval) | Các đoạn output nhúng trong file này | Đối chiếu từng con số với lệnh đã chạy; chạy lại các lệnh tự kiểm của từng CP |

*(Lưu ý: mọi câu trả lời và số liệu bên trên đều lấy từ output lệnh đã chạy thật trong repo này.)*
