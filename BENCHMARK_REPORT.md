# Benchmark & Observability Report - Day 14

**Họ tên:** Nguyễn Phi Hoàng
**MSSV:** 2A202603952
**Ngày chạy:** 26/11/2026
**Môi trường:** Windows 11 + Docker Desktop (Linux engine, Docker 29.5.3), stack `k5-day14-observability` (agent ×1/×3 + Nginx + Prometheus + Grafana + Jaeger + Locust), load test local bằng `load_test.py`/`run_eval.py` trên Python 3.12 (WSL/container).

> Mọi con số dưới đây lấy từ file JSON/CSV trong `reports/` và `benchmark-results/` + ảnh trong `screenshots/`, không ước lượng.

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Mock LLM có base latency ~150–250 ms; 500 ms đủ dư địa cho jitter mà vẫn bắt được suy giảm thật (queue, upstream chậm) |
| Error rate `/ask` | < 2 % | Upstream LLM thật hay trả 429/503 ngẫu nhiên (~1 %); >2 % nghĩa là đã vượt khả năng retry của client |
| Accuracy trên golden dataset | ≥ 85 % (mục tiêu 100 % sau khi sửa KB) | Eval theo keyword, mỗi câu có thể trượt nhẹ; 85 % là ngưỡng chặn deploy trong CI |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2, 300 requests, `MOCK_SLOW_RATE=0.03`)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.07 | 189.2 | 222.5 | 1694.1 | 1.00 % | PASS |
| 10 | 37.74 | 190.1 | 219.4 | 1701.3 | 0.33 % | PASS |
| 50 | 103.47 | 195.5 | 248.9 | 1710.5 | 0.00 % | PASS |
| 100 | 135.34 | 205.4 | 329.1 | 1698.6 | 0.67 % | PASS |

File: `reports/load_v2_c1.json`, `load_v2_c10.json`, `load_v2_c50.json`, `load_v2_c100.json`.

**Nhận xét:** RPS tăng gần tuyến tính từ 1 → 50 (4 → 103 req/s) nhưng **chững lại ở c=100** (chỉ 135 req/s) vì agent chạy single-process asyncio: mock LLM "ngủ" bằng `asyncio.sleep` nên không tốn CPU, nhưng tổng throughput bị chặn bởi chu kỳ event loop + chi phí serialize HTTP. p50 gần như không đổi (~190 ms) còn p95 tăng nhẹ (222 → 329 ms) do hàng đợi sâu hơn ở c=100.

### 2.2 Tail latency (`MOCK_SLOW_RATE`, 300 requests, concurrency 20)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 188.6 | 216.5 | 230.8 |
| 0.03 (mặc định) | 228.9 | 218.5 | 1694.9 |
| 0.1 | 317.9 | 1682.4 | 1712.6 |

File: `reports/load_v2_slow_0.json`, `load_v2_slow_0.03.json`, `load_v2_slow_0.1.json`.

**Nhận xét:** Chỉ số **p99 nhạy nhất** với request chậm: 3 % request chậm đẩy p99 từ 231 ms lên ~1,7 s trong khi p95 gần như không đổi; khi 10 % request chậm thì **p95 mới vọt** (218 → 1682 ms). avg chỉ tăng nhẹ (189 → 318 ms) và **che giấu hoàn toàn tail latency** — vì vậy SLO phải đặt theo p95/p99, không đặt theo trung bình.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`, golden dataset 23 câu)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3 % (1/23) | 91.3 % (21/23) | **100 % (23/23)** |
| Avg tokens / câu | 55.9 | 109.0 | 113.7 |
| Tổng cost (USD) | $0.000388 | $0.000759 | $0.000790 |
| Cost / câu đúng (USD) | $0.0000970 | $0.0000083 | $0.0000069 |
| Quality gate | FAIL | PASS (≥80 %) | PASS (≥100 %) |

File: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`.

**Những câu v2 trả lời sai ban đầu và cách sửa** (sửa `KNOWLEDGE_BASE` trong `develop/utils/mock_llm.py`, không đụng golden dataset):

| ID | Keyword bị thiếu | Đã sửa gì |
|---|---|---|
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry HPA: "Kubernetes HPA (Horizontal Pod Autoscaler) scale số pod dựa trên CPU, memory hoặc custom metrics như RPS hay độ dài hàng đợi." |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry JWT: "API key là chuỗi bí mật cố định, không tự hết hạn. JWT là token có chữ ký số, chứa thông tin user và thời điểm hết hạn; server xác minh chữ ký mà không cần tra database." |

**Nhận xét trade-off v1 vs v2:** v2 chính xác hơn gấp ~21 lần (91,3 % vs 4,3 %) vì có bước retrieval (RAG); đổi lại prompt dài thêm (context) nên **tốn ~2× token/câu** (109 vs 56) và cost/câu tăng, nhưng **cost / câu ĐÚNG** lại thấp hơn (8,3e-6 vs 9,7e-5 USD) — "cost / câu đúng" mới là chỉ số so sánh fair giữa hai phiên bản. Latency p95 của eval gần như bằng nhau (210 vs 215 ms). Sau khi sửa KB, v2 đạt 100 % với +4,7 token/câu (~+4 %) và không regression câu nào.

**Quality gate trong CI:** job `.github/workflows/eval.yml` chạy agent v2 + `run_eval.py --min-accuracy 0.85` trên pull_request; `run_eval.py` thoát với exit code 1 khi accuracy < ngưỡng **hoặc** có câu regression so với baseline → job fail → GitHub chặn merge.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải — `screenshots/grafana-dashboard.png` (58,9 req/s, error 0,93 %, latency 292 ms, in-flight 17, cost $0.1257)
- [x] Trace chậm trong Jaeger — `screenshots/jaeger-slow-trace.png`
- [x] Trace lỗi trong Jaeger (span có `LLMError`) — `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts Prometheus với ≥ 2 alert **firing** — `screenshots/prometheus-alert-firing.png`

### 4.2 Trả lời Exercise 7.4

1. **p95 vs avg:** khi có tải, avg ~290 ms nhưng p95 ~330 ms và p99 ~1,7 s; khoảng cách avg–p99 chính là phần user bị chậm do tail latency — nhìn avg sẽ tưởng hệ thống khoẻ.
2. **Requests/s theo instance:** Nginx chia đều đều traffic (round-robin) giữa 2 instance agent; khi scale lên 3 instance, Prometheus tự thấy 3 target qua DNS discovery (không cần sửa config).
3. **Input tokens/s > output tokens/s:** prompt gửi đi gồm SYSTEM_PROMPT + context retrieve + câu hỏi (dài hơn), còn câu trả lời mock ngắn → input luôn lớn hơn output.
4. **`curl http://localhost:8080/metrics` → 404:** Nginx chủ động block `/metrics` (`location = /metrics { return 404; }`) vì metric là thông tin nội bộ (route, traffic) — chỉ Prometheus scrape trực tiếp `agent:8000/metrics` trong mạng nội bộ.

### 4.3 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert firing | Thời gian tới lúc firing | Panel phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` (+ load 40 users) | `AgentHighErrorRate` | ~18–20 % lỗi kéo dài; alert vượt 5 % lúc 15:51:52, **firing sau ~1 phút** (`for: 1m`) | Golden Signals — Error rate + panel "Requests/s theo status code" (đường 503) |
| B | — *(không chạy riêng, tail latency đã thấy ở bảng 2.2)* | — | — | — |
| C | Load 40–60 users liên tục | `LLMCostBurnRateHigh` | burn ~$1,8–2,4/giờ; vượt $2/giờ lúc 15:55:42, **firing sau ~2 phút** (`for: 2m`) | Stat "LLM cost" + panel token/cost |
| D | `docker pause` 1 instance agent (15:40:25) | `AgentInstanceDown` | Prometheus mất target lúc 15:40:27, **firing sau ~35 giây** (`for: 30s`) | Panel "Instances up" (2 → 1) |
| E | `AGENT_VERSION=v1` | **không alert nào firing** | — | — |

**Thí nghiệm E không làm alert nào firing — phát hiện trong production bằng cách nào?** Loại sự cố "hệ thống vẫn xanh nhưng trả lời sai/chậm hơn" (regression chất lượng) không nằm trong 4 Golden Signals. Ba cách phát hiện: (1) gắn label phiên bản vào metric (`agent_info{version}`) và so sánh metric theo version (llm_tokens, cost); (2) chạy **eval quality gate** trên golden dataset trước mỗi deploy và trong CI (exit code chặn merge); (3) canary deploy + so sánh SLO/error-budget giữa bản mới và bản cũ trước khi rollout toàn bộ.

> Unit test alert rules: `promtool test rules /p/alert_rules_test.yml` → **SUCCESS**.

### 4.4 Debug bằng trace

Trace chậm nhất (tìm được trong Jaeger, sort theo duration):

- `trace_id`: `e46eb582842759e030dcd1baf427bb3c`
- Tổng thời gian: **1,7 s (1664 ms)** (bắt đầu 16:04:59.091)
- Span chiếm nhiều thời gian nhất: **`chat mock-llm-small` (~1,64 s, ~98 %)** — mock LLM bị inject slow (MOCK_SLOW_RATE); còn lại `agent.retrieve_context` chỉ 25,1 ms
- Dòng log JSON tương ứng (grep theo `trace_id` trong `docker compose -p k5-day14-observability logs agent`):

```json
{"ts": "2026-11-26T09:05:00.754304+00:00", "level": "INFO", "service": "observable-agent", "instance": "243e4758b2c5", "event": "llm_call", "trace_id": "e46eb582842759e030dcd1baf427bb3c", "span_id": "ac6265a31521f7df", "request_id": "5a04b7164f0a", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 74, "output_tokens": 37, "cost_usd": 3.3e-05, "llm_ms": 1636.4}
{"ts": "2026-11-26T09:05:00.754778+00:00", "level": "INFO", "service": "observable-agent", "instance": "243e4758b2c5", "event": "http_request", "trace_id": "e46eb582842759e030dcd1baf427bb3c", "span_id": "ac6265a31521f7df", "request_id": "5a04b7164f0a", "method": "POST", "route": "/ask", "status": 200, "ms": 1663.3}
```

`llm_ms = 1636.4` trong log khớp đúng span `chat mock-llm-small` trong trace — xác nhận thời gian nằm ở bước gọi LLM, không phải ở retrieval hay HTTP.

Trace lỗi:

- `trace_id`: `396ebbb6ec66bf13af0b5b6c38252fa5`
- Span lỗi: `chat mock-llm-small` — status ERROR, message `LLMError: Upstream LLM error: 503 Service Unavailable (mock)`, attribute `error.type=upstream_unavailable`; endpoint trả **503** cho client sau 102 ms.
- Dòng log JSON khớp (cùng `trace_id`):

```json
{"ts": "2026-11-26T08:54:49.420184+00:00", "level": "INFO", "service": "observable-agent", "instance": "243e4758b2c5", "event": "llm_error", "trace_id": "396ebbb6ec66bf13af0b5b6c38252fa5", "span_id": "94268ce1da69ba17", "request_id": "98da2f84ff1f", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
{"ts": "2026-11-26T08:54:49.420429+00:00", "level": "INFO", "service": "observable-agent", "instance": "243e4758b2c5", "event": "http_request", "trace_id": "396ebbb6ec66bf13af0b5b6c38252fa5", "span_id": "94268ce1da69ba17", "request_id": "98da2f84ff1f", "method": "POST", "route": "/ask", "status": 503, "ms": 101.9}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, ramp 10, 2 phút)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 59.7 | 190 | 220 | 1700 | 72/7116 (~1 %) |
| 3 | 59.6 | 190 | 220 | 1700 | 72/7094 (~1 %) |

File: `benchmark-results/scale_1_stats.csv`, `scale_3_stats.csv`.

**Giải thích:** Scale 1 → 3 **không cải thiện** RPS/p95 vì nút thắt không phải CPU mà là **sleep giả lập latency của mock LLM** (async, không chiếm CPU) — thêm instance chỉ thêm cùng một "ổ cắm chậm". RPS ~59,6 giữ nguyên vì số lượng người dùng (100) và thời gian "ngủ" không đổi. Trong thực tế, khi nút thắt là CPU/model, thêm instance sẽ tăng tuyến tính RPS — điều này cho thấy **phải đo để biết nút thắt nằm ở đâu trước khi scale**.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. **SLO phải đặt theo percentile (p95/p99), không theo average** — avg che giấu tail latency; chỉ 3 % request chậm đã đẩy p99 lên gấp 7 lần trong khi avg chỉ tăng ~20 %.
  2. **Đo trước khi scale** — benchmark scale cho thấy thêm instance không giúp gì khi nút thắt là sleep/IO; phải biết nút thắt (CPU, upstream, lock) trước.
  3. **Alert theo SLO + chaos test** — alert chỉ đáng tin khi đã được kích hoạt thử: mình đã làm `AgentHighErrorRate`, `AgentInstanceDown`, `LLMCostBurnRateHigh` firing thật và đo thời gian phát hiện (30 s – 2 phút, tuỳ `for` clause).
- Nếu đưa agent này lên production thật, sẽ thêm:
  1. Alert cho **suy giảm chất lượng**: chạy eval định kỳ theo schedule + alert khi accuracy giảm (và label `agent_info{version}` để so phiên bản).
  2. Metric/alert cho **hàng đợi và saturation per-instance** (`agent_in_flight_requests` > ngưỡng) vì load balancer chỉ biết /ready.
  3. Trace **từ client đến LLM provider thật** (propagate trace context qua outbound HTTP) để phân biệt chậm ở agent hay ở OpenAI/Anthropic.
