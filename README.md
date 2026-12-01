# TokaiHub Tool

Tool Termux cho **Roblox trên Android (root)** — nạp cookie `.ROBLOSECURITY`, mở game theo PlaceID / link / server VIP, webhook Discord monitor, autoexec script.

> **Repo:** [github.com/longtokaiikari-source/TokaiHub-Tool](https://github.com/longtokaiikari-source/TokaiHub-Tool)

**Minh bạch hoàn toàn:**
- Chỉ có 2 loại network call: Roblox official API (verify cookie) + Discord webhook do user tự nhập
- Không proxy, không middleman, không hardcoded API ẩn
- Cookie chỉ lưu local tại `~/.tokaihub_config.json`, không gửi đi đâu

---

## Yêu cầu

- Termux + root (`su` hoạt động)
- Python 3.9+
- Roblox đã được mở ít nhất 1 lần (để tạo file `Cookies` DB)

---

## Cài đặt

```sh
pkg update -y && pkg install -y python git
git clone https://github.com/longtokaiikari-source/TokaiHub-Tool ~/TokaiHub-Tool
cd ~/TokaiHub-Tool
python launch.py
```

Không cần cài thư viện ngoài — Python stdlib thuần.

---

## Dùng nhanh

### Menu tương tác
```sh
python launch.py
```

| Lựa chọn | Chức năng |
|---|---|
| `[1]` | Nạp cookie → mở Roblox |
| `[2]` | Mở game theo PlaceID / link |
| `[3]` | Nạp cookie → vào game luôn |
| `[4]` | Mở Roblox (đăng nhập thủ công / Quick Login) |
| `[5]` | Cài Discord Webhook (monitor RAM định kỳ) |
| `[6]` | Cài Autoexec Script |

### Dòng lệnh
```sh
python launch.py --cookie                    # nạp cookie rồi mở app
python launch.py 2753915549                  # mở thẳng PlaceID
python launch.py --cookie 2753915549         # nạp cookie + vào game
python launch.py --login                     # mở app login thủ công
python launch.py --package com.roblox.client 2753915549
```

---

## Cấu trúc

```
TokaiHub-Tool/
├── launch.py           # entry point
├── tokaihub_core.py    # toàn bộ logic (open source, không .so)
├── .gitignore
└── README.md
```

---

## Network calls (đầy đủ, không có gì khác)

| Endpoint | Mục đích | Khi nào |
|---|---|---|
| `https://users.roblox.com/v1/users/authenticated` | Xác thực cookie | Chỉ khi user chọn nạp cookie |
| `https://discord.com/api/webhooks/...` | Gửi monitor embed | Chỉ khi user tự cài webhook URL |

